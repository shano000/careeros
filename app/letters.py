"""Tailored cover letters for CareerOS jobs.

A letter is assembled from the job posting and the user's tailored resume
draft for that job. Facts come only from that draft (which is itself grounded
in verified sources). Sentences are framing around those facts; anything the
user later adds is flagged for them to confirm. Structure and checks follow
Harvard career services' cover-letter guidance: one page, addressed to a
person where possible, why this role and organization, why you (with
evidence), a closing that asks for a conversation and thanks the reader,
factual tone, not overusing "I", same font as the resume.
"""
from __future__ import annotations

import hashlib
import html
import io
import json
import os
import re
from datetime import date
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from . import document, export
from . import standards as std

router = APIRouter(prefix='/api/career')

HARVARD_COLLEGE = 'Harvard career services'
HARVARD_GSAS = 'Harvard GSAS guide'
SOURCES = {
    HARVARD_COLLEGE: 'https://careerservices.fas.harvard.edu/resources/create-a-strong-resume',
    HARVARD_GSAS: 'https://careerservices.fas.harvard.edu/resources/gsas-cv-cover-letter-guide-2/',
}
FLOWERY = re.compile(r"\b(passionate|passion|dream (job|company)|perfect fit|thrilled|rockstar|ninja|guru|synerg\w*|go-getter|"
                     r"think outside the box|hard-?working|team player|detail-oriented|results-driven|self-starter|world-class|best-in-class)\b", re.I)


class LetterDoc(BaseModel):
    name: str = ''
    location: str = ''
    phone: str = ''
    email: str = ''
    linkedin: str = ''
    date: str = ''
    recipient: str = ''          # e.g. "Ms. Jane Smith" — blank → Hiring Manager
    recipient_title: str = ''
    employer: str = ''
    salutation: str = ''
    paragraphs: list[str] = Field(default_factory=list)
    closing: str = 'Sincerely,'
    template: str = 'modern'


# ------------------------------------------------------------------ building

def _norm(t: str) -> str:
    return re.sub(r'\W+', ' ', (t or '').lower()).strip()


def _clause(bullet: str) -> str:
    """'Built a marketplace.' -> 'built a marketplace' (keeps acronyms)."""
    b = re.sub(r'^[-•\s]+', '', bullet).rstrip(' .;')
    if len(b) > 1 and b[1].islower():
        b = b[0].lower() + b[1:]
    return b


def _join(items: list[str]) -> str:
    items = [i for i in items if i]
    if len(items) <= 1:
        return ''.join(items)
    return ', '.join(items[:-1]) + ' and ' + items[-1]


def _education_phrase(lines: list[str]) -> str:
    out = []
    for ln in lines[:2]:
        parts = [p.strip() for p in ln.split(',') if p.strip()]
        if len(parts) < 2:
            continue
        degree, school = parts[0], next((p for p in parts[1:] if re.search(r'universit|college|institute|school', p, re.I)), parts[1])
        ongoing = bool(re.search(r'(19|20)\d{2}\s*[-–]\s*\w', ln)) or re.search(r'expected|in progress|present', ln, re.I)
        out.append(f'{degree} studies at {school}' if ongoing else f'a {degree} from {school}')
    return _join(out)


def _relevance(job: dict, skills: list[str]):
    words = re.findall(r"[a-z][a-z+#.\-]{2,}", (job['title'] + ' ' + job['description']).lower())
    vocab = {w.strip('.-') for w in words} - {'the', 'and', 'with', 'for', 'our', 'you', 'your', 'will', 'are'}
    terms = [s for s in skills if re.search(r'(?<!\w)' + re.escape(s) + r'(?!\w)', job['title'] + ' ' + job['description'], re.I)]
    def score(text: str) -> float:
        toks = {t.strip('.-') for t in re.findall(r"[a-z][a-z+#.\-]{2,}", text.lower())}
        return 3 * sum(bool(re.search(r'(?<!\w)' + re.escape(t) + r'(?!\w)', text, re.I)) for t in terms) + len(toks & vocab) + (0.5 if re.search(r'\d', text) else 0)
    return score, terms


def build_letter(job: dict, draft: dict, today: date | None = None) -> LetterDoc:
    doc = document.ResumeDoc(**draft['doc'])
    matched = [m['requirement']['skill'] for m in draft['analysis'].get('matches', []) if m.get('matched') and m['requirement'].get('skill')]
    score, terms = _relevance(job, doc.skills)
    ref = job['title'] + '\n' + job['description'] + '\n' + document.to_text(document.render_lines(doc))
    facts_text = (' '.join(doc.skills) + ' ' + ' '.join(b for r in doc.experience for b in r.bullets)).lower()
    NOT_SKILL = {'associate', 'bachelor', 'master', 'degree', 'phd', 'doctorate', 'diploma', 'experience', 'years'}
    focus = [s for s in dict.fromkeys(matched + terms) if s.lower() not in NOT_SKILL and len(s) > 1 and s.lower() in facts_text]
    focus = list(dict.fromkeys(std.display_skill(s, ref) for s in focus))[:3]
    title = job['title'].strip()
    employer = job['employer'].strip()

    # 1. Opening: role, organization, who you are (Harvard: why you're writing, position, brief status)
    opening = f'I am writing to apply for the {title} position at {employer}.'
    edu = _education_phrase(doc.education)
    if edu:
        opening += f' My background combines {edu} with hands-on product and engineering work.' if doc.experience else f' My background includes {edu}.'
    if len(focus) >= 2:
        opening += f' The role’s focus on {_join(focus)} closely matches the work I have been doing.'

    # 2–3. Why you: strongest roles, their most relevant bullets, verbatim facts
    rel = lambda r: sum(score(b) for b in sorted(r.bullets, key=score, reverse=True)[:2]) + (2 if not r.end else 0)
    roles = sorted(doc.experience, key=rel, reverse=True)
    paras = [opening]
    if roles:
        r = roles[0]
        top = sorted(r.bullets, key=score, reverse=True)[:2]
        lead = f'As {r.title} at {r.company}' if r.company else f'As {r.title}'
        text = f'{lead}, I {_clause(top[0])}.' if top else ''
        if len(top) > 1:
            text += f' In the same role, I {_clause(top[1])}.'
        if text:
            paras.append(text)
    # Second example: prefer a relevant role with a measured result (Harvard: quantify).
    rest = roles[1:]
    numeric = [r for r in rest if any(re.search(r'\d', b) for b in r.bullets) and rel(r) > 0]
    best_rest = rel(rest[0]) if rest else 0
    numeric = [r for r in numeric if rel(r) >= best_rest * 0.5]
    second = (numeric or rest or [None])[0]
    skills = []
    for x in sorted(doc.skills, key=score, reverse=True):
        if score(x) <= 0 or ' and ' in x or any(x.lower() in y.lower() or y.lower() in x.lower() for y in skills):
            continue
        skills.append(x)
    skills = skills[:4]
    mid = []
    if second:
        b = sorted(second.bullets, key=lambda x: (bool(re.search(r'\d', x)), score(x)), reverse=True)[0] if second.bullets else ''
        if b:
            lead = ('Earlier, as ' if second.end else 'Alongside that, as ') + f'{second.title}' + (f' at {second.company}' if second.company else '')
            mid.append(f'{lead}, I {_clause(b)}.')
    third = next((r for r in rest if r is not second and r.bullets and rel(r) > 0), None)
    if third:
        b = max(third.bullets, key=score)
        mid.append(f'As {third.title}' + (f' at {third.company}' if third.company else '') + f', I also {_clause(b)}.')
    if skills:
        mid.append(f'Across these roles I have worked with {_join(skills)}.')
    if mid:
        paras.append(' '.join(mid))

    # 4. Closing: ask for a conversation, thank the reader
    reach = ' or '.join(x for x in (doc.phone, doc.email) if x)
    paras.append(f'Thank you for considering my application. My resume is attached, and I would welcome the chance to discuss how '
                 f'my experience could support {employer}’s work on this role.' + (f' I can be reached at {reach}.' if reach else ''))
    today = today or date.today()
    return LetterDoc(name=doc.name, location=doc.location, phone=doc.phone, email=doc.email, linkedin=doc.linkedin,
                     date=f'{today:%B} {today.day}, {today.year}', employer=employer, paragraphs=paras, template=doc.template)


# ------------------------------------------------------------------ rendering

def salutation(d: LetterDoc) -> str:
    if d.salutation.strip():
        return d.salutation.strip()
    return f'Dear {d.recipient.strip()},' if d.recipient.strip() else 'Dear Hiring Manager,'


def blocks(d: LetterDoc) -> list[tuple[str, str]]:
    contact = '  |  '.join(x for x in (d.location, d.phone, d.email, d.linkedin) if x)
    out = [('name', d.name), ('contact', contact), ('gap', ''), ('line', d.date), ('gap', '')]
    for x in (d.recipient, d.recipient_title, d.employer):
        if x.strip():
            out.append(('line', x.strip()))
    out += [('gap', ''), ('line', salutation(d)), ('gap', '')]
    out += [('para', p.strip()) for p in d.paragraphs if p.strip()]
    out += [('line', d.closing or 'Sincerely,'), ('line', d.name)]
    return out


def to_text(d: LetterDoc) -> str:
    out = []
    for k, v in blocks(d):
        if k == 'gap':
            out.append('')
        elif k == 'para':
            out += [v, '']
        else:
            out.append(v)
    return re.sub(r'\n{3,}', '\n\n', '\n'.join(out)).strip() + '\n'


def to_html(d: LetterDoc) -> str:
    t = export.TEMPLATES.get(d.template, export.TEMPLATES['modern'])
    e = html.escape
    parts = [f'<div style="font-family:{t["_web_font"]};color:#1a1a1a;font-size:13px;line-height:1.5">']
    for k, v in blocks(d):
        if k == 'name':
            parts.append(f'<div style="font-size:22px;font-weight:700{";text-align:center" if t["center_header"] else ""}">{e(v)}</div>')
        elif k == 'contact':
            parts.append(f'<div style="font-size:12px;color:#555;margin:2px 0 4px{";text-align:center" if t["center_header"] else ""}">{e(v)}</div>')
        elif k == 'gap':
            parts.append('<div style="height:10px"></div>')
        elif k == 'para':
            parts.append(f'<p style="margin:0 0 10px">{e(v)}</p>')
        else:
            parts.append(f'<div>{e(v)}</div>')
    parts.append('</div>')
    return ''.join(parts)


def to_pdf(d: LetterDoc) -> bytes:
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.lib.enums import TA_CENTER
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
    t = export.TEMPLATES.get(d.template, export.TEMPLATES['modern'])
    buf = io.BytesIO()
    m = max(0.75, t['margins_in']) * inch
    pdf = SimpleDocTemplate(buf, pagesize=letter, topMargin=m, bottomMargin=m, leftMargin=m, rightMargin=m,
                            title=f'{d.name} cover letter', author=d.name)
    size = max(10.5, t['body_size'])
    al = TA_CENTER if t['center_header'] else 0
    st = {
        'name': ParagraphStyle('n', fontName=t['_pdf_font_bold'], fontSize=t['name_size'], leading=t['name_size'] * 1.2, alignment=al),
        'contact': ParagraphStyle('c', fontName=t['_pdf_font'], fontSize=10, leading=13, alignment=al, spaceAfter=4),
        'line': ParagraphStyle('l', fontName=t['_pdf_font'], fontSize=size, leading=size * 1.35),
        'para': ParagraphStyle('p', fontName=t['_pdf_font'], fontSize=size, leading=size * 1.4, spaceAfter=size * 0.9),
    }
    flow = []
    for k, v in blocks(d):
        if k == 'gap':
            flow.append(Spacer(1, size * 0.9))
        else:
            flow.append(Paragraph(html.escape(v), st[k]))
    pdf.build(flow)
    return buf.getvalue()


def to_docx(d: LetterDoc) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Inches, Pt
    t = export.TEMPLATES.get(d.template, export.TEMPLATES['modern'])
    doc = Document()
    for s in doc.sections:
        s.top_margin = s.bottom_margin = s.left_margin = s.right_margin = Inches(max(0.75, t['margins_in']))
    normal = doc.styles['Normal']
    normal.font.name = t['body_font']
    normal.font.size = Pt(max(10.5, t['body_size']))
    for k, v in blocks(d):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(0 if k in ('line', 'contact', 'name') else 8)
        if k == 'gap':
            continue
        r = p.add_run(v)
        if k == 'name':
            r.bold = True
            r.font.size = Pt(t['name_size'])
        if k == 'contact':
            r.font.size = Pt(10)
        if k in ('name', 'contact') and t['center_header']:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def pages(d: LetterDoc) -> int:
    return max(1, len(re.findall(rb'/Type\s*/Page[^s]', to_pdf(d))))


# ------------------------------------------------------------------ checks

def _rule(id, label, sources, ok, detail='', fix='', where=None):
    return dict(id=id, label=label, sources=sources, ok=bool(ok), detail=detail, fix='' if ok else fix, where=where or [])


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r'(?<=[.!?])\s+', text or '') if s.strip()]


def check(d: LetterDoc, generated: list[str] | None = None, resume_template: str | None = None) -> list[dict]:
    body = ' '.join(d.paragraphs)
    sents = sentences(body)
    words = len(body.split())
    n = pages(d)
    out = []
    out.append(_rule('length', 'Fits on one page', [HARVARD_COLLEGE], n == 1 and words <= 450, f'{words} words · {n} page{"s" if n > 1 else ""}',
                     'Keep it to about 250–400 words. Cut repeated points first.'))
    out.append(_rule('header', 'Your contact details and the date at the top', [HARVARD_GSAS], bool(d.email and d.phone and d.date),
                     '', 'Add your email, phone and today’s date above the greeting.'))
    out.append(_rule('person', 'Addressed to a named person', [HARVARD_COLLEGE, HARVARD_GSAS], bool(d.recipient.strip()),
                     d.recipient or 'Currently “Dear Hiring Manager”',
                     'Look for the hiring manager or recruiter on the posting or the company’s LinkedIn page. If you can’t find one, “Dear Hiring Manager” is fine.'))
    first = d.paragraphs[0] if d.paragraphs else ''
    out.append(_rule('opening', 'Opening names the role and organization', [HARVARD_GSAS],
                     d.employer.lower() in first.lower() and len(first) > 40, '',
                     'Start by saying which position you’re applying for and at which organization.'))
    personal = generated is None or _norm(first) != _norm(generated[0] if generated else '')
    out.append(_rule('why_them', 'Says why you want this organization', [HARVARD_COLLEGE, HARVARD_GSAS], personal,
                     '' if personal else 'The opening is still the generated version',
                     f'Add one specific, true reason you want to work at {d.employer or "this organization"}: its product, mission, team or a project you admire.'))
    mids = d.paragraphs[1:-1]
    out.append(_rule('why_you', 'Explains why you, with real examples', [HARVARD_GSAS], len(mids) >= 1 and sum(len(m.split()) for m in mids) >= 50,
                     f'{len(mids)} middle paragraph{"s" if len(mids) != 1 else ""}',
                     'Use one or two paragraphs to connect your strongest experience to what the job needs.'))
    out.append(_rule('evidence', 'Backs claims with facts or numbers', [HARVARD_COLLEGE], bool(re.search(r'\d|%', ' '.join(mids))),
                     '', 'Where it’s true, mention a number: users, accuracy, team size, time saved.'))
    last = d.paragraphs[-1] if d.paragraphs else ''
    out.append(_rule('closing', 'Closing asks to talk and thanks the reader', [HARVARD_GSAS],
                     bool(re.search(r'thank', last, re.I) and re.search(r'discuss|conversation|interview|speak|talk|meet', last, re.I)), '',
                     'End by offering to discuss the role and thanking the reader.'))
    i_start = sum(1 for s in sents if re.match(r"(I|I'm|I’m|I've|I’ve)\b", s))
    out.append(_rule('pronouns', 'Doesn’t overuse “I”', [HARVARD_COLLEGE], not sents or i_start / len(sents) <= 0.4,
                     f'{i_start} of {len(sents)} sentences start with “I”', 'Start some sentences with the work, the result or the organization instead of “I”.'))
    fl = sorted({m.group(0).lower() for m in FLOWERY.finditer(body)})
    out.append(_rule('tone', 'Factual, not flowery', [HARVARD_COLLEGE], not fl, '', 'Replace these with specifics: ' + ', '.join(fl), fl))
    br = re.findall(r'\[[^\]]+\]', body)
    out.append(_rule('placeholders', 'No placeholders left', [HARVARD_COLLEGE], not br, '', 'Fill in or delete: ' + ', '.join(br[:3]), br))
    out.append(_rule('paragraphs', '3–5 short paragraphs', [HARVARD_GSAS], 3 <= len(d.paragraphs) <= 5 and all(len(p.split()) <= 140 for p in d.paragraphs),
                     f'{len(d.paragraphs)} paragraphs', 'Use an opening, one or two middle paragraphs and a closing; split long paragraphs.'))
    if resume_template:
        out.append(_rule('match', 'Same font and style as your resume', [HARVARD_COLLEGE], d.template == resume_template,
                         '', 'Switch the letter to the same template as your resume.'))
    return out


def summary(rules: list[dict]) -> dict:
    return dict(rules=rules, met=sum(r['ok'] for r in rules), total=len(rules), sources=SOURCES)


# ------------------------------------------------------------------ API

def _career():
    from . import career
    return career


def _draft_for_job(jid: str, draft_id: str | None):
    c = _career()
    if draft_id:
        return c.get('draft', draft_id)
    app = next((a for a in c.records('application') if a['job_id'] == jid), None)
    if app:
        return c.get('draft', app['draft_id'])
    ds = [d for d in c.records('draft') if d['job_id'] == jid and d.get('document_type') == 'resume']
    if not ds:
        raise HTTPException(409, 'Tailor a resume for this job first; the letter uses the same facts')
    return max(ds, key=lambda d: d['created_at'])


class NewLetter(BaseModel):
    draft_id: str | None = None


@router.post('/jobs/{jid}/letter')
def create_letter(jid: str, req: NewLetter):
    c = _career()
    job = c.get('job', jid)
    draft = _draft_for_job(jid, req.draft_id)
    d = build_letter(job, draft)
    rec = dict(id=c.ident(), job_id=jid, draft_id=draft['id'], employer=job['employer'], title=job['title'], doc=d.model_dump(),
               generated=list(d.paragraphs), approved_hash=None, history=[dict(action='created', at=c.now())], created_at=c.now())
    for a in c.records('application'):
        if a['job_id'] == jid:
            a['letter_id'] = rec['id']
            c.save('application', a)
    return c.save('letter', rec)


@router.get('/letters')
def list_letters():
    return [dict(id=l['id'], job_id=l['job_id'], employer=l['employer'], title=l['title'], approved=bool(l['approved_hash']), created_at=l['created_at'])
            for l in sorted(_career().records('letter'), key=lambda l: l['created_at'], reverse=True)]


@router.get('/letters/{lid}')
def get_letter(lid: str):
    return _career().get('letter', lid)


class LetterEdit(BaseModel):
    doc: LetterDoc


@router.put('/letters/{lid}')
def edit_letter(lid: str, req: LetterEdit):
    c = _career()
    l = c.get('letter', lid)
    if req.doc.template not in export.TEMPLATES:
        req.doc.template = 'modern'
    l['doc'] = req.doc.model_dump()
    l['approved_hash'] = None
    l['history'].append(dict(action='edited', at=c.now()))
    return c.save('letter', l)


def review(l: dict) -> dict:
    c = _career()
    d = LetterDoc(**l['doc'])
    draft = c.get('draft', l['draft_id'])
    gen = {_norm(s) for p in l.get('generated', []) for s in sentences(p)}
    added = [s for p in d.paragraphs for s in sentences(p) if _norm(s) not in gen]
    facts = [b for r in draft['doc']['experience'] for b in r['bullets'] if _norm(_clause(b)) and _norm(_clause(b)) in _norm(' '.join(d.paragraphs))]
    rules = check(d, l.get('generated'), draft['doc'].get('template'))
    return dict(preview_html=to_html(d), text=to_text(d), checks=summary(rules), added_text=added, facts_used=facts,
                approved=l['approved_hash'] == c.digest(json.dumps(l['doc'], sort_keys=True)))


@router.get('/letters/{lid}/review')
def review_letter(lid: str):
    return review(_career().get('letter', lid))


class LetterApprove(BaseModel):
    facts_true: bool = False
    added_text_true: bool = False


@router.post('/letters/{lid}/approve')
def approve_letter(lid: str, req: LetterApprove):
    c = _career()
    l = c.get('letter', lid)
    r = review(l)
    if not req.facts_true or (r['added_text'] and not req.added_text_true):
        raise HTTPException(409, 'Confirm that every statement in the letter is true')
    if any(x['id'] == 'placeholders' and not x['ok'] for x in r['checks']['rules']):
        raise HTTPException(409, 'Fill in or remove the [bracketed] placeholders first')
    l['approved_hash'] = c.digest(json.dumps(l['doc'], sort_keys=True))
    l['history'].append(dict(action='approved', at=c.now()))
    return c.save('letter', l)


def letter_name(d: LetterDoc, job: dict, fmt: str) -> str:
    clean = lambda s: re.sub(r'[^A-Za-z0-9]+', '_', s or '').strip('_')
    return f"{clean(d.name) or 'Cover'}_{clean(job['employer'])}_{clean(std.clean_title(job['title']))}_Cover_Letter.{fmt}"


@router.get('/letters/{lid}/export/{fmt}')
def export_letter(lid: str, fmt: Literal['txt', 'docx', 'pdf']):
    c = _career()
    l = c.get('letter', lid)
    if l['approved_hash'] != c.digest(json.dumps(l['doc'], sort_keys=True)):
        raise HTTPException(409, 'Review and approve this version first')
    d = LetterDoc(**l['doc'])
    data = {'txt': lambda: to_text(d).encode(), 'docx': lambda: to_docx(d), 'pdf': lambda: to_pdf(d)}[fmt]()
    job = c.get('job', l['job_id'])
    name = letter_name(d, job, fmt)
    from . import accounts
    out_dir = accounts.output_root() / name.rsplit('.', 1)[0]
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / name).write_bytes(data)
    l['history'].append(dict(action='export', format=fmt, sha256=hashlib.sha256(data).hexdigest(), path=str(out_dir / name), at=c.now()))
    c.save('letter', l)
    media = {'txt': 'text/plain', 'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'pdf': 'application/pdf'}[fmt]
    return Response(data, media_type=media, headers={'Content-Disposition': f'attachment; filename="{name}"'})
