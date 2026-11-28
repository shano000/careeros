"""UniStudio: university-standard academic CVs.

Builds an academic CV from the verified career vault (master resume and
LinkedIn) and lets the user add what only they know: research interests,
publications, presentations and references. Section structure and checks
follow Harvard Griffin GSAS's CV guide and the University of Washington
Career & Internship Center's academic CV guidance: contact then education,
reverse-chronological sections, consistent citation style, references on the
last page, name and page number on every page, 10–12 pt, ~1 inch margins.
Nothing is invented: entries come from verified sources or the user.
"""
from __future__ import annotations

import html
import io
import re
from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import document, guidelines, pipeline

router = APIRouter()

HARVARD = 'Harvard GSAS CV guide'
UW = 'UW Career Center'
SOURCES = {
    HARVARD: 'https://careerservices.fas.harvard.edu/resources/gsas-cv-cover-letter-guide-2/',
    UW: 'https://careers.uw.edu/resources/academic-careers-cvs/',
}

TEMPLATES = {
    'academic': dict(label='Academic (Times)', pdf_font='Times-Roman', pdf_bold='Times-Bold', pdf_italic='Times-Italic',
                     docx_font='Times New Roman', web_font="'Times New Roman', Times, serif", size=11, margins=1.0),
    'modern': dict(label='Modern (Calibri)', pdf_font='Helvetica', pdf_bold='Helvetica-Bold', pdf_italic='Helvetica-Oblique',
                   docx_font='Calibri', web_font="Calibri, 'Segoe UI', system-ui, sans-serif", size=10.5, margins=1.0),
}

SECTION_ORDER = [
    ('education', 'EDUCATION'), ('interests', 'RESEARCH INTERESTS'), ('research', 'RESEARCH EXPERIENCE'),
    ('publications', 'PUBLICATIONS'), ('presentations', 'PRESENTATIONS'), ('teaching', 'TEACHING EXPERIENCE'),
    ('awards', 'HONORS & AWARDS'), ('projects', 'SELECTED PROJECTS'), ('professional', 'PROFESSIONAL EXPERIENCE'),
    ('leadership', 'LEADERSHIP & SERVICE'), ('certifications', 'CERTIFICATIONS'), ('skills', 'TECHNICAL SKILLS'),
    ('memberships', 'PROFESSIONAL MEMBERSHIPS'),
]


class CVEntry(BaseModel):
    title: str = ''
    org: str = ''
    location: str = ''
    dates: str = ''
    details: list[str] = Field(default_factory=list)


class Pub(BaseModel):
    authors: str = ''          # "Doe, Jane; Smith, Alex A."
    year: str = ''
    title: str = ''
    venue: str = ''            # journal, conference or event
    volume: str = ''
    pages: str = ''
    doi: str = ''
    location: str = ''         # for presentations
    status: Literal['published', 'in press', 'submitted', 'in preparation'] = 'published'


class Ref(BaseModel):
    name: str = ''
    title: str = ''
    org: str = ''
    email: str = ''
    phone: str = ''
    relationship: str = ''


class CVSection(BaseModel):
    key: str
    heading: str
    entries: list[CVEntry] = Field(default_factory=list)
    items: list[str] = Field(default_factory=list)
    pubs: list[Pub] = Field(default_factory=list)


class CVDoc(BaseModel):
    name: str = ''
    location: str = ''
    phone: str = ''
    email: str = ''
    linkedin: str = ''
    website: str = ''
    sections: list[CVSection] = Field(default_factory=list)
    references: list[Ref] = Field(default_factory=list)
    citation_style: Literal['APA', 'IEEE', 'MLA', 'Chicago'] = 'APA'
    template: str = 'academic'
    target: str = ''


# ------------------------------------------------------------------ citations

def _authors(raw: str) -> list[tuple[str, str]]:
    out = []
    for a in [x.strip() for x in re.split(r';|\band\b', raw or '') if x.strip()]:
        if ',' in a:
            last, first = [p.strip() for p in a.split(',', 1)]
        else:
            parts = a.split()
            last, first = parts[-1], ' '.join(parts[:-1])
        out.append((last, first))
    return out


def _initials(first: str) -> str:
    return ' '.join(p[0] + '.' for p in re.split(r'[\s.]+', first) if p)


def cite(p: Pub, style: str, me: str = '') -> str:
    """Return a citation with <b>/<i> markup; the CV owner's name is bold (UW)."""
    e = html.escape
    names = _authors(p.authors)
    my_last = (me.split()[-1] if me.split() else '').lower().strip('.,')
    if my_last in ('iii', 'ii', 'jr', 'sr', 'iv') and len(me.split()) > 1:
        my_last = me.split()[-2].lower().strip('.,')
    def fmt(last, first, how):
        s = {'apa': f'{last}, {_initials(first)}', 'ieee': f'{_initials(first)} {last}', 'inv': f'{last}, {first}', 'nat': f'{first} {last}'}[how].strip(', ')
        s = e(s)
        return f'<b>{s}</b>' if last.lower() == my_last and my_last else s
    yr = {'in press': 'in press', 'submitted': 'submitted', 'in preparation': 'in preparation'}.get(p.status, p.year or 'n.d.')
    t, v = e(p.title.rstrip('.')), e(p.venue)
    if style == 'IEEE':
        a = [fmt(l, f, 'ieee') for l, f in names]
        auth = (', '.join(a[:-1]) + ' and ' + a[-1]) if len(a) > 1 else ''.join(a)
        parts = [f'{auth}, “{t},”', f'<i>{v}</i>' if v else '', f'vol. {e(p.volume)}' if p.volume else '', f'pp. {e(p.pages)}' if p.pages else '', e(yr)]
        s = ', '.join(x for x in parts[1:] if x)
        return f'{parts[0]} {s}.' + (f' doi: {e(p.doi)}.' if p.doi else '')
    if style == 'MLA':
        a = [fmt(*names[0], 'inv')] + [fmt(l, f, 'nat') for l, f in names[1:]] if names else []
        auth = a[0] if len(a) == 1 else (f'{a[0]}, and {a[1]}' if len(a) == 2 else (f'{a[0]}, et al' if a else ''))
        bits = [f'<i>{v}</i>' if v else '', f'vol. {e(p.volume)}' if p.volume else '', e(yr), f'pp. {e(p.pages)}' if p.pages else '']
        return f'{auth}. “{t}.” ' + ', '.join(x for x in bits if x) + '.'
    if style == 'Chicago':
        a = [fmt(*names[0], 'inv')] + [fmt(l, f, 'nat') for l, f in names[1:]] if names else []
        auth = ', '.join(a[:-1]) + ', and ' + a[-1] if len(a) > 1 else ''.join(a)
        tail = f' <i>{v}</i>' if v else ''
        tail += f' {e(p.volume)}' if p.volume else ''
        tail += f': {e(p.pages)}' if p.pages else ''
        return f'{auth}. {e(yr)}. “{t}.”{tail}.' + (f' https://doi.org/{e(p.doi)}.' if p.doi else '')
    # APA 7
    a = [fmt(l, f, 'apa') for l, f in names]
    auth = (', '.join(a[:-1]) + ', &amp; ' + a[-1]) if len(a) > 1 else ''.join(a)
    tail = f' <i>{v}</i>' if v else ''
    tail += f', <i>{e(p.volume)}</i>' if p.volume else ''
    tail += f', {e(p.pages)}' if p.pages else ''
    if p.location:
        tail += f', {e(p.location)}'
    return f'{auth} ({e(yr)}). {t}.{tail}.' + (f' https://doi.org/{e(p.doi)}' if p.doi else '')


# ------------------------------------------------------------------ building

def _date_key(dates: str) -> tuple:
    if re.search(r'present|current|expected', dates or '', re.I):
        return (1, '9999')
    yrs = re.findall(r'(19|20)(\d{2})', dates or '')
    mon = {m: i for i, m in enumerate(['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'], 1)}
    last = re.findall(r'([A-Za-z]{3})[a-z]*\.?\s+((?:19|20)\d{2})', dates or '')
    if last:
        m, y = last[-1]
        return (0, f'{y}-{mon.get(m.lower(), 0):02d}')
    return (0, (yrs[-1][0] + yrs[-1][1]) if yrs else '0000')


def _classify(title: str, company: str) -> str:
    t = f'{title} {company}'.lower()
    if re.search(r'research|scientist|\blab\b|machine learning intern|ml intern|fellow', t):
        return 'research'
    if re.search(r'tutor|teach|instructor|lecturer|professor|\bta\b|faculty', t):
        return 'teaching'
    if re.search(r'resident advisor|senator|student government|volunteer|council|committee|ambassador|orientation', t):
        return 'leadership'
    return 'professional'


def _edu_entry(line: str) -> CVEntry:
    parts = [p.strip() for p in line.split(',') if p.strip()]
    dates = ' – '.join(re.findall(r'(?:[A-Z][a-z]{2,8}\.?\s+)?(?:19|20)\d{2}', line))
    gpa = re.search(r'GPA[:\s]*([0-9.]+)', line)
    deg = parts[0] if parts else line
    m = re.match(r'(M\.S\.|B\.S\.|B\.A\.|M\.A\.|Ph\.D\.|MBA|M\.B\.A\.|B\.Sc\.|M\.Sc\.)\s+(.*)', deg)
    title = f'{m.group(1)} in {m.group(2)}' if m else deg
    org = next((p for p in parts[1:] if re.search(r'universit|college|institute|school', p, re.I)), parts[1] if len(parts) > 1 else '')
    return CVEntry(title=title, org=org, dates=dates, details=[f'GPA: {gpa.group(1)}'] if gpa else [])


def _human(start: str, end: str) -> str:
    s = document.human_date(start) if start else ''
    e = document.human_date(end) if end else ('Present' if start else '')
    return f'{s} – {e}' if s else e


def build_from_vault(target: str = '') -> CVDoc:
    from . import career
    srcs = [s for s in career.records('source') if s['verified']]
    base = next((s for s in srcs if s['kind'] == 'resume' and len(s['text']) > 200), None) or next((s for s in srcs if s['kind'] == 'linkedin' and len(s['text']) > 200), None)
    if not base:
        raise HTTPException(409, 'Add and verify a resume or LinkedIn source in the CareerOS vault first')
    linked = next((s for s in srcs if s['kind'] == 'linkedin' and len(s['text']) > 200), None)
    a = pipeline.analyze_text(base['text'], target or 'research teaching', 'Academic CV')
    rd = document.build_doc(a.resume, a.job, [])
    secs: dict[str, CVSection] = {k: CVSection(key=k, heading=h) for k, h in SECTION_ORDER}

    edu_lines = rd.education or []
    for ln in edu_lines:
        secs['education'].entries.append(_edu_entry(ln))
    for r in rd.experience:
        k = _classify(r.title, r.company)
        secs[k].entries.append(CVEntry(title=r.title, org=r.company, location=r.location, dates=_human(r.start, r.end), details=list(r.bullets)))

    # Activities and honors listed under education on LinkedIn.
    if linked:
        ltxt = linked['text'].splitlines()
        for li, ln in enumerate(ltxt):
            if ln.strip().lower().startswith('activities:'):
                prev = next((x for x in reversed(ltxt[:li]) if x.strip()), '')
                school = next((e.org for e in secs['education'].entries if e.org and e.org.lower() in prev.lower()), '')
                for item in ln.split(':', 1)[1].split(';'):
                    bits = [b.strip() for b in item.split(',') if b.strip()]
                    if not bits:
                        continue
                    org, role = bits[0], ', '.join(bits[1:])
                    if re.search(r'honou?r|society|award|dean|scholar', org, re.I):
                        secs['memberships'].entries.append(CVEntry(title=role or 'Member', org=org))
                    else:
                        loc = next((e.location for e in secs['teaching'].entries + secs['research'].entries + secs['leadership'].entries if school and e.org == school and e.location), '')
                        secs['leadership'].entries.append(CVEntry(title=role or org, org=f'{org}, {school}' if school else org, location=loc))
        cert_block = re.search(r'LICENSES & CERTIFICATIONS\n(.*?)(?:\n\n|\Z)', linked['text'], re.S)
        if cert_block:
            for ln in cert_block.group(1).splitlines():
                p = [x.strip() for x in ln.split('|')]
                if len(p) >= 3:
                    secs['certifications'].entries.append(CVEntry(title=p[0] + (f' ({p[3]})' if len(p) > 3 else ''), org=p[1], dates=p[2]))
    if not secs['certifications'].entries:
        secs['certifications'].items = list(rd.certifications)
    # Honors that appear on education lines (e.g. "First Class Pass") stay with their entries.
    secs['skills'].items = list(rd.skills)

    # Projects start empty: portfolio PDFs extract as fragments, and project
    # descriptions should be the user's own words.

    # A school's location is known when a verified role there lists it.
    for e in secs['education'].entries:
        if not e.location:
            e.location = next((r.location for r in rd.experience if r.company and r.company.lower() == e.org.lower() and r.location), '')
    for s in secs.values():
        s.entries.sort(key=lambda e: _date_key(e.dates), reverse=True)
    return CVDoc(name=rd.name, location=rd.location, phone=rd.phone, email=rd.email, linkedin=rd.linkedin, website=rd.website,
                 sections=[secs[k] for k, _ in SECTION_ORDER], target=target)


# ------------------------------------------------------------------ rendering

def blocks(d: CVDoc) -> list[tuple[str, object]]:
    out: list[tuple[str, object]] = [('name', d.name), ('contact', '  |  '.join(x for x in (d.location, d.phone, d.email, d.linkedin, d.website) if x))]
    for s in d.sections:
        has = s.entries or [i for i in s.items if i.strip()] or s.pubs
        if not has:
            continue
        out.append(('heading', s.heading))
        for e in s.entries:
            left = f'<b>{html.escape(e.title)}</b>' + (f', {html.escape(e.org)}' if e.org else '')
            right = ', '.join(x for x in (html.escape(e.location), html.escape(e.dates)) if x)
            out.append(('entry', (left, right)))
            for dl in e.details:
                if dl.strip():
                    out.append(('bullet', html.escape(dl.strip())))
        if s.key == 'skills' or s.key == 'interests':
            txt = ', '.join(i.strip() for i in s.items if i.strip()) if s.key == 'skills' else ' '.join(i.strip() for i in s.items if i.strip())
            if txt:
                out.append(('plain', html.escape(txt)))
        elif s.items:
            for i in s.items:
                if i.strip():
                    out.append(('bullet', html.escape(i.strip())))
        pubs = sorted(s.pubs, key=lambda p: ({'in preparation': 3, 'submitted': 2, 'in press': 1}.get(p.status, 0), p.year), reverse=True)
        for n, p in enumerate(pubs, 1):
            out.append(('cite', (f'[{n}] ' if d.citation_style == 'IEEE' else '') + cite(p, d.citation_style, d.name)))
    refs = [r for r in d.references if r.name.strip()]
    if refs:
        out.append(('heading', 'REFERENCES'))
        for r in refs:
            out.append(('ref', r))
    return out


def _strip(t: str) -> str:
    return html.unescape(re.sub(r'<[^>]+>', '', t))


def to_text(d: CVDoc) -> str:
    out = []
    for k, v in blocks(d):
        if k == 'entry':
            out.append(_strip(v[0]) + (f'  ({_strip(v[1])})' if v[1] else ''))
        elif k == 'bullet':
            out.append('- ' + _strip(v))
        elif k == 'ref':
            out.append('; '.join(x for x in (v.name, v.title, v.org, v.email, v.phone) if x))
        elif k == 'heading':
            out += ['', v]
        else:
            out.append(_strip(v))
    return '\n'.join(out).strip() + '\n'


def to_html(d: CVDoc) -> str:
    t = TEMPLATES.get(d.template, TEMPLATES['academic'])
    p = [f'<div style="font-family:{t["web_font"]};color:#111;font-size:13px;line-height:1.45">']
    for k, v in blocks(d):
        if k == 'name':
            p.append(f'<div style="text-align:center;font-size:22px;font-weight:700">{html.escape(v)}</div>')
        elif k == 'contact':
            p.append(f'<div style="text-align:center;font-size:12px;color:#444;margin:2px 0 6px">{html.escape(v)}</div>')
        elif k == 'heading':
            p.append(f'<div style="font-weight:700;font-size:13px;letter-spacing:.04em;border-bottom:1px solid #999;margin:14px 0 6px;padding-bottom:2px">{html.escape(v)}</div>')
        elif k == 'entry':
            p.append(f'<div style="display:flex;justify-content:space-between;gap:12px;margin-top:6px"><span>{v[0]}</span><span style="white-space:nowrap;color:#333">{v[1]}</span></div>')
        elif k == 'bullet':
            p.append(f'<div style="margin:2px 0 2px 18px;text-indent:-10px">•&nbsp;{v}</div>')
        elif k == 'cite':
            p.append(f'<div style="margin:3px 0 3px 22px;text-indent:-22px">{v}</div>')
        elif k == 'ref':
            r = v
            p.append(f'<div style="margin-top:6px"><b>{html.escape(r.name)}</b>{", " + html.escape(r.title) if r.title else ""}<br>{html.escape(r.org)}<br>{html.escape(" | ".join(x for x in (r.email, r.phone) if x))}{"<br><span style=color:#555>" + html.escape(r.relationship) + "</span>" if r.relationship else ""}</div>')
        else:
            p.append(f'<div>{v}</div>')
    p.append('</div>')
    return ''.join(p)


def to_pdf(d: CVDoc) -> bytes:
    from reportlab.lib.enums import TA_CENTER, TA_RIGHT
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    t = TEMPLATES.get(d.template, TEMPLATES['academic'])
    sz = t['size']
    buf = io.BytesIO()
    m = t['margins'] * inch
    doc = SimpleDocTemplate(buf, pagesize=letter, topMargin=m, bottomMargin=m, leftMargin=m, rightMargin=m, title=f'{d.name} CV', author=d.name)
    S = lambda name, **kw: ParagraphStyle(name, **{**dict(fontName=t['pdf_font'], fontSize=sz, leading=sz * 1.3), **kw})
    st = dict(name=S('n', fontName=t['pdf_bold'], fontSize=16, leading=20, alignment=TA_CENTER), contact=S('c', fontSize=10, alignment=TA_CENTER, spaceAfter=4),
              heading=S('h', fontName=t['pdf_bold'], spaceBefore=10, spaceAfter=3), plain=S('p'), bullet=S('b', leftIndent=14, bulletIndent=4),
              cite=S('ci', leftIndent=22, firstLineIndent=-22, spaceAfter=2), right=S('r', alignment=TA_RIGHT), left=S('l'))
    width = letter[0] - 2 * m
    flow = []
    for k, v in blocks(d):
        if k == 'heading':
            flow.append(Paragraph(html.escape(v), st['heading']))
            tb = Table([['']], colWidths=[width], rowHeights=[1])
            tb.setStyle(TableStyle([('LINEABOVE', (0, 0), (-1, 0), 0.6, '#888888')]))
            flow.append(tb)
            flow.append(Spacer(1, 3))
        elif k == 'entry':
            tb = Table([[Paragraph(v[0], st['left']), Paragraph(v[1], st['right'])]], colWidths=[width * 0.68, width * 0.32])
            tb.setStyle(TableStyle([('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 0), ('TOPPADDING', (0, 0), (-1, -1), 3),
                                    ('BOTTOMPADDING', (0, 0), (-1, -1), 1), ('VALIGN', (0, 0), (-1, -1), 'TOP')]))
            flow.append(tb)
        elif k == 'bullet':
            flow.append(Paragraph(v, st['bullet'], bulletText='•'))
        elif k == 'ref':
            r = v
            lines = [f'<b>{html.escape(r.name)}</b>' + (f', {html.escape(r.title)}' if r.title else ''), html.escape(r.org),
                     html.escape(' | '.join(x for x in (r.email, r.phone) if x)), html.escape(r.relationship)]
            flow.append(KeepTogether([Spacer(1, 4)] + [Paragraph(x, st['plain']) for x in lines if x]))
        else:
            flow.append(Paragraph(v if k != 'name' and k != 'contact' else html.escape(v), st.get(k, st['plain'])))

    def later(canvas, _doc):
        canvas.saveState()
        canvas.setFont(t['pdf_font'], 9)
        canvas.drawRightString(letter[0] - m, letter[1] - m * 0.6, f'{d.name} — Curriculum Vitae — {canvas.getPageNumber()}')
        canvas.restoreState()

    def first(canvas, _doc):
        canvas.saveState()
        canvas.setFont(t['pdf_font'], 9)
        canvas.drawRightString(letter[0] - m, m * 0.5, str(canvas.getPageNumber()))
        canvas.restoreState()
    doc.build(flow, onFirstPage=first, onLaterPages=later)
    return buf.getvalue()


def to_docx(d: CVDoc) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Pt
    t = TEMPLATES.get(d.template, TEMPLATES['academic'])
    doc = Document()
    sec = doc.sections[0]
    sec.top_margin = sec.bottom_margin = sec.left_margin = sec.right_margin = Inches(t['margins'])
    doc.styles['Normal'].font.name = t['docx_font']
    doc.styles['Normal'].font.size = Pt(t['size'])
    width = sec.page_width - sec.left_margin - sec.right_margin
    # Header with name and page number on every page (UW).
    hp = sec.header.paragraphs[0]
    hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    hr = hp.add_run(f'{d.name} — Curriculum Vitae — ')
    hr.font.size = Pt(9)
    run = hp.add_run()
    for tag, text in (('begin', None), (None, 'PAGE'), ('end', None)):
        if tag:
            el = OxmlElement('w:fldChar'); el.set(qn('w:fldCharType'), tag); run._r.append(el)
        else:
            el = OxmlElement('w:instrText'); el.set(qn('xml:space'), 'preserve'); el.text = text; run._r.append(el)
    run.font.size = Pt(9)

    def rich(p, markup):
        for part in re.split(r'(<b>.*?</b>|<i>.*?</i>)', markup):
            if not part:
                continue
            r = p.add_run(_strip(part))
            r.bold = part.startswith('<b>')
            r.italic = part.startswith('<i>')
    for k, v in blocks(d):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(1)
        if k == 'name':
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r = p.add_run(v); r.bold = True; r.font.size = Pt(16)
        elif k == 'contact':
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.add_run(v).font.size = Pt(10)
        elif k == 'heading':
            p.paragraph_format.space_before = Pt(10)
            r = p.add_run(v); r.bold = True
            pPr = p._p.get_or_add_pPr(); bdr = OxmlElement('w:pBdr'); b = OxmlElement('w:bottom')
            for a_, v_ in (('w:val', 'single'), ('w:sz', '4'), ('w:space', '1'), ('w:color', '888888')):
                b.set(qn(a_), v_)
            bdr.append(b); pPr.append(bdr)
        elif k == 'entry':
            p.paragraph_format.tab_stops.add_tab_stop(width, WD_TAB_ALIGNMENT.RIGHT)
            p.paragraph_format.space_before = Pt(4)
            rich(p, v[0] + ('\t' + v[1] if v[1] else ''))
        elif k == 'bullet':
            p.style = doc.styles['List Bullet']
            rich(p, v)
        elif k == 'cite':
            p.paragraph_format.left_indent = Inches(0.3)
            p.paragraph_format.first_line_indent = Inches(-0.3)
            rich(p, v)
        elif k == 'ref':
            r = v
            p.paragraph_format.space_before = Pt(4)
            rr = p.add_run(r.name); rr.bold = True
            if r.title:
                p.add_run(', ' + r.title)
            for x in (r.org, ' | '.join(y for y in (r.email, r.phone) if y), r.relationship):
                if x:
                    q = doc.add_paragraph(x); q.paragraph_format.space_after = Pt(0)
        else:
            rich(p, v)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def pages(d: CVDoc) -> int:
    return max(1, len(re.findall(rb'/Type\s*/Page[^s]', to_pdf(d))))


# ------------------------------------------------------------------ checks

ACRONYM_OK = {'STEM', 'USA', 'IEEE', 'ACM', 'GPA', 'CEO', 'CTO', 'SQL', 'API', 'NASA', 'NSF', 'NIH', 'MIT', 'UCLA'}


def _rule(id, label, sources, ok, detail='', fix='', where=None):
    return dict(id=id, label=label, sources=sources, ok=bool(ok), detail=detail, fix='' if ok else fix, where=where or [])


def check(d: CVDoc) -> list[dict]:
    t = TEMPLATES.get(d.template, TEMPLATES['academic'])
    sec = {s.key: s for s in d.sections}
    filled = [s for s in d.sections if s.entries or [i for i in s.items if i.strip()] or s.pubs]
    out = []
    miss = [k for k, v in (('email', d.email), ('phone', d.phone), ('city and state', d.location)) if not v.strip()]
    out.append(_rule('contact', 'Name and full contact details at the top', [UW], d.name and not miss,
                     'Complete' if not miss else 'Missing: ' + ', '.join(miss), 'Add your ' + ', '.join(miss) + '.'))
    out.append(_rule('edu_first', 'Education comes first', [UW, HARVARD], bool(filled) and filled[0].key == 'education', '',
                     'Move Education to the top, right after your contact details.'))
    edu = sec.get('education')
    bad_edu = [e.title or e.org for e in (edu.entries if edu else []) if not (e.title and e.org and e.dates and e.location)]
    out.append(_rule('edu_full', 'Each degree lists field, school, location and date', [UW, HARVARD], edu and edu.entries and not bad_edu,
                     'Complete' if not bad_edu else 'Incomplete: ' + ', '.join(bad_edu),
                     'Give degree and field, institution, city and state, and graduation (or expected) date. Add your thesis title and advisor if you have them.', bad_edu))
    undated = [e.title for s in d.sections if s.key not in ('memberships',) for e in s.entries if not e.dates.strip()]
    out.append(_rule('dated', 'Every entry is dated', [UW], not undated, f'{len(undated)} without dates' if undated else 'All dated',
                     'Add dates (month and year, or terms) to: ' + ', '.join(undated[:4]), undated))
    unordered = [s.heading for s in d.sections if [e.dates for e in s.entries] != [e.dates for e in sorted(s.entries, key=lambda e: _date_key(e.dates), reverse=True)]]
    out.append(_rule('order', 'Newest first within each section', [HARVARD, UW], not unordered, '',
                     'Reorder these sections newest first: ' + ', '.join(unordered), unordered))
    acad = [k for k in ('research', 'teaching', 'publications', 'presentations') if k in sec and (sec[k].entries or sec[k].pubs)]
    out.append(_rule('academic', 'Research or teaching experience shown', [HARVARD], bool(acad),
                     ', '.join(sec[k].heading.title() for k in acad) if acad else '',
                     'Add research assistantships, lab work, theses, TA roles, tutoring or guest lectures.'))
    interests = sec.get('interests')
    out.append(_rule('interests', 'Research interests stated', [UW], bool(interests and ' '.join(interests.items).strip()), '',
                     'Add one or two lines on the questions or areas you want to work on. Admissions and hiring committees read this first.'))
    pubs = [p for s in d.sections for p in s.pubs]
    incomplete = [p.title or '(untitled)' for p in pubs if not (p.authors and p.title and (p.venue or p.status != 'published'))]
    out.append(_rule('citations', f'Publications use one citation style ({d.citation_style})', [UW, HARVARD], not incomplete,
                     f'{len(pubs)} listed' if pubs else 'None yet — you can list submitted or in-preparation work',
                     'Complete authors, title and venue for: ' + ', '.join(incomplete[:3]), incomplete))
    bullets = [b for s in d.sections for e in s.entries for b in e.details if b.strip() and not b.startswith('GPA')]
    weak = [b for b in bullets if not guidelines._verb(b) or guidelines.PRONOUNS.search(b)]
    out.append(_rule('verbs', 'Descriptions start with action verbs, no “I”', [HARVARD], not weak, f'{len(bullets) - len(weak)} of {len(bullets)}',
                     'Start each line with a verb (Taught, Analyzed, Built) and drop “I” or “we”.', weak[:5]))
    refs = [r for r in d.references if r.name.strip()]
    inc = [r.name for r in refs if not (r.title and r.org and (r.email or r.phone))]
    out.append(_rule('references', 'Three references, listed last', [UW], len(refs) >= 3 and not inc,
                     f'{len(refs)} listed' + (f'; incomplete: {", ".join(inc)}' if inc else ''),
                     'List 3 references (usually professors or supervisors) with title, institution, email and phone. Ask each one first.'))
    acr = sorted({w for s in d.sections for e in s.entries for w in re.findall(r'\b[A-Z]{3,}\b', e.org + ' ' + e.title) if w not in ACRONYM_OK})
    out.append(_rule('acronyms', 'Organizations spelled out, not abbreviated', [UW], not acr, '', 'Write these out in full: ' + ', '.join(acr), acr))
    out.append(_rule('header', 'Name and page number on every page', [UW], True, 'Added automatically'))
    out.append(_rule('format', 'Readable font and margins (10–12 pt, ~1 inch)', [HARVARD, UW], 10 <= t['size'] <= 12 and 0.75 <= t['margins'] <= 1.0,
                     f'{t["size"]} pt, {t["margins"]} in margins', 'Use 10–12 pt text and 0.75–1 inch margins.'))
    n = pages(d)
    out.append(_rule('length', 'Most important information on page one; no padding', [HARVARD], n <= 6, f'{n} page{"s" if n > 1 else ""}',
                     'Academic CVs have no page limit, but 2–5 pages is typical for graduate students. Remove items that don’t support the application.'))
    return out


def summary(rules: list[dict]) -> dict:
    return dict(rules=rules, met=sum(r['ok'] for r in rules), total=len(rules), sources=SOURCES)


# ------------------------------------------------------------------ API

def _c():
    from . import career
    return career


@router.get('/uni')
def page():
    from pathlib import Path
    return FileResponse(Path(__file__).resolve().parent.parent / 'static' / 'uni.html')


class Build(BaseModel):
    target: str = ''


@router.post('/api/uni/build')
def build(req: Build):
    c = _c()
    d = build_from_vault(req.target)
    return c.save('cv', dict(id=c.ident(), doc=d.model_dump(), created_at=c.now(), updated_at=c.now()))


@router.get('/api/uni/cvs')
def list_cvs():
    return [dict(id=x['id'], target=x['doc'].get('target', ''), updated_at=x.get('updated_at')) for x in
            sorted(_c().records('cv'), key=lambda x: x.get('updated_at', ''), reverse=True)]


@router.get('/api/uni/cvs/{cid}')
def get_cv(cid: str):
    return _c().get('cv', cid)


class Save(BaseModel):
    doc: CVDoc


@router.put('/api/uni/cvs/{cid}')
def save_cv(cid: str, req: Save):
    c = _c()
    x = c.get('cv', cid)
    if req.doc.template not in TEMPLATES:
        req.doc.template = 'academic'
    x['doc'] = req.doc.model_dump()
    x['updated_at'] = c.now()
    return c.save('cv', x)


@router.post('/api/uni/render')
def render(req: Save):
    d = req.doc
    return dict(preview_html=to_html(d), checks=summary(check(d)))


@router.post('/api/uni/export/{fmt}')
def export_cv(fmt: Literal['pdf', 'docx', 'txt'], req: Save):
    d = req.doc
    data = {'pdf': lambda: to_pdf(d), 'docx': lambda: to_docx(d), 'txt': lambda: to_text(d).encode()}[fmt]()
    name = re.sub(r'[^A-Za-z0-9]+', '_', d.name or 'CV').strip('_') + f'_Academic_CV.{fmt}'
    media = {'txt': 'text/plain', 'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'pdf': 'application/pdf'}[fmt]
    return Response(data, media_type=media, headers={'Content-Disposition': f'attachment; filename="{name}"'})
