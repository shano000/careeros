"""Persistent local CareerOS workflow. Source-backed claims; no submission client."""
from __future__ import annotations
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Literal
from fastapi import APIRouter, HTTPException, UploadFile, File
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field
from . import pipeline, document, export, extraction, standards as std, guidelines as guide

router = APIRouter(prefix='/api/career')

def db_path():
    if os.environ.get('CAREEROS_DB'):
        return Path(os.environ['CAREEROS_DB'])
    from . import accounts
    cur = accounts.current_db()
    if cur: return cur
    reg = accounts.load()
    return accounts.db_path(reg[0])

def db():
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.execute('CREATE TABLE IF NOT EXISTS records (id TEXT PRIMARY KEY, kind TEXT NOT NULL, body TEXT NOT NULL)')
    return con

def save(kind, obj):
    with db() as con:
        con.execute('INSERT OR REPLACE INTO records VALUES (?,?,?)', (obj['id'], kind, json.dumps(obj)))
    return obj

def get(kind, ident):
    with db() as con:
        row = con.execute('SELECT body FROM records WHERE id=? AND kind=?', (ident, kind)).fetchone()
    if not row: raise HTTPException(404, f'{kind} not found')
    return json.loads(row[0])

def records(kind):
    with db() as con:
        return [json.loads(r[0]) for r in con.execute('SELECT body FROM records WHERE kind=? ORDER BY rowid DESC', (kind,))]

def now(): return datetime.now(timezone.utc).isoformat()
def ident(): return str(uuid.uuid4())
def digest(text): return hashlib.sha256(text.encode()).hexdigest()

class Source(BaseModel):
    label: str = Field(min_length=1, max_length=300)
    kind: Literal['resume', 'portfolio', 'linkedin', 'website', 'github']
    text: str = Field(min_length=1, max_length=500000)
    origin: str = ''

class Verify(BaseModel):
    verified: bool

@router.post('/sources')
def add_source(req: Source):
    if not req.text.strip(): raise HTTPException(400, 'Source is empty')
    return save('source', dict(id=ident(), **req.model_dump(), sha256=digest(req.text), verified=False, created_at=now()))

@router.post('/sources/upload')
async def upload_source(kind: Literal['resume','portfolio','linkedin','website','github'], file: UploadFile = File(...)):
    data = await file.read(5*1024*1024+1)
    if len(data)>5*1024*1024: raise HTTPException(413, '5 MB maximum')
    if Path(file.filename or '').suffix.lower() not in {'.txt','.md','.csv','.json','.pdf','.docx'}:
        raise HTTPException(400, 'Use PDF, DOCX, TXT, MD, CSV or JSON')
    result = extraction.extract(data, file.filename or '')
    if not result.text.strip(): raise HTTPException(400, 'No extractable text; OCR is not available')
    source = add_source(Source(label=file.filename or 'Upload', kind=kind, text=result.text))
    source['extraction_flags'] = [f.model_dump() for f in result.flags]
    return save('source',source)

@router.get('/sources')
def sources(): return records('source')

@router.post('/sources/{sid}/verify')
def verify(sid: str, req: Verify):
    s = get('source',sid); s['verified']=req.verified; s['reviewed_at']=now()
    out = save('source',s)
    from . import sync; sync.trigger('vault source ' + ('verified' if req.verified else 'unverified') + ': ' + s['label'])
    return out

class Job(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    employer: str = ''
    description: str = Field(min_length=20, max_length=100000)
    url: str = ''
    compensation: str = ''
    deadline: str = ''

@router.post('/jobs')
def import_job(req: Job):
    # A URL is provenance, never an instruction to bypass a site's access policy.
    if req.url and not req.url.startswith(('https://','http://')): raise HTTPException(400,'URL must use HTTP(S)')
    return save('job',dict(id=ident(), **req.model_dump(), created_at=now()))

@router.get('/jobs')
def jobs(): return records('job')

class Build(BaseModel):
    resume_source_id: str
    evidence_source_ids: list[str] = Field(default_factory=list)
    document_type: Literal['resume', 'proposal'] = 'resume'

@router.post('/jobs/{jid}/build')
def build(jid: str, req: Build):
    job = get('job',jid)
    source = get('source',req.resume_source_id)
    if source['kind'] not in {'resume','linkedin'} or not source['verified']:
        raise HTTPException(409,'Select a reviewed, verified resume or LinkedIn source')
    evidence = [source]
    for sid in dict.fromkeys(req.evidence_source_ids):
        s=get('source',sid)
        if not s['verified']: raise HTTPException(409,'All selected evidence must be verified')
        if sid != source['id']: evidence.append(s)
    analysis = pipeline.analyze_text(source['text'],job['description'],job['title'])
    doc = document.build_doc(analysis.resume, analysis.job, [], layout='hybrid')
    untailored = doc.model_copy(deep=True)
    # Select and order only. Never infer new claims from a job posting or portfolio.
    relevance = relevance_scorer(analysis, job)
    doc.skills.sort(key=relevance, reverse=True)
    relevant_skills = [s for s in doc.skills if relevance(s) > 0]
    doc.skills = (relevant_skills + [s for s in doc.skills if s not in relevant_skills])[:max(MAX_SKILLS, len(relevant_skills))]
    tailoring = select_relevant(doc, relevance)
    cross=[]
    for s in evidence:
        a=pipeline.analyze_text(s['text'],job['description'],job['title'])
        for m in a.matches:
            if m.matched:
                cross.append(dict(requirement=m.requirement.text, skill=m.requirement.skill, source_id=s['id'],source_label=s['label'],source_sha256=s['sha256'],quotes=[e.text for e in m.evidence]))
    if req.document_type == 'resume':
        projects = select_projects(cross, evidence[1:], doc, relevance)
        if projects:
            doc.extras.append(document.DocSection(key='projects', heading='SELECTED PROJECTS', items=projects))
            tailoring['projects_added'] = projects
        if not doc.summary.strip():
            best = best_sentences(source['text'], relevance, 2)
            if best:
                doc.summary = ' '.join(best)
                tailoring['summary_from_source'] = best
    measured = None
    if req.document_type == 'resume':
        doc, measured = meet_standards(doc, untailored, job, relevance, tailoring)
    if req.document_type == 'proposal':
        doc = document.ResumeDoc(name=doc.name,email=doc.email,phone=doc.phone,extras=[
            document.DocSection(key='scope',heading='REQUESTED SCOPE — FOR DISCUSSION',kind='plain',items=[job['title'], 'Scope, rates, timeline and deliverables require agreement.']),
            document.DocSection(key='evidence',heading='RELEVANT CAREER EVIDENCE',items=list(dict.fromkeys(quote + ' [Source: ' + e['source_label'] + ']' for e in cross for quote in e['quotes']))),
        ])
    eligibility=[line.strip() for line in job['description'].splitlines() if re.search(r'citizen|authoriz|sponsor|clearance|travel|residen|license|licence',line,re.I)]
    draft=dict(id=ident(),job_id=jid,source_ids=[s['id'] for s in evidence],source_hashes={s['id']:s['sha256'] for s in evidence},document_type=req.document_type,baseline_doc=doc.model_dump(),doc=doc.model_dump(),analysis=analysis.model_dump(),evidence=cross,eligibility_review=eligibility,tailoring=tailoring,standards=measured,evidence_backed=[f['skill'] for f in tailoring.get('applied_fixes',[]) if not f['skill'].startswith('Headline')],approved_hash=None,history=[],created_at=now())
    return save('draft',draft)

def meet_standards(doc, untailored, job, relevance, tailoring):
    """Hold the tailored draft to the ResumeIQ bar.
    1. Try not to let tailoring score below the untailored resume: if dropping roles
       cost points (usually by hiding years of experience), restore the most
       relevant dropped roles one at a time until it recovers.
    2. Apply the only ResumeIQ fixes that need no user input: skills that a
       bullet on this draft already demonstrates.
    Returns the final doc and before/after measurements."""
    before = std.measure(untailored, job)
    after = std.measure(doc, job)
    if after['score'] < before['score'] and tailoring['dropped_roles']:
        originals = {(r.title, r.company): r for r in untailored.experience}
        restored = []
        for d in sorted(tailoring['dropped_roles'], key=lambda r: -r['score']):
            role = originals.get((d['title'], d['company']))
            if not role: continue
            trial = doc.model_copy(deep=True)
            r = role.model_copy(deep=True)
            r.bullets = sorted(r.bullets, key=relevance, reverse=True)[:MIN_BULLETS]
            order = [(x.title, x.company) for x in untailored.experience]
            trial.experience = sorted(trial.experience + [r], key=lambda x: order.index((x.title, x.company)))
            m = std.measure(trial, job)
            if m['score'] > after['score']:
                doc, after = trial, m
                restored.append(dict(title=r.title, company=r.company, reason='Kept so your full experience counts toward the posting'))
                tailoring['dropped_roles'] = [x for x in tailoring['dropped_roles'] if (x['title'], x['company']) != (r.title, r.company)]
                tailoring['kept_roles'].append(dict(title=r.title, company=r.company, score=d['score'], bullets_kept=len(r.bullets), bullets_total=len(role.bullets), restored=True))
            if after['score'] >= before['score']: break
        if restored: tailoring['restored_roles'] = restored
    if after['score'] < before['score']:
        # Measured results are scarce: swap a trimmed bullet with a number back
        # in for the weakest bullet of its role when that recovers points.
        originals = {(r.title, r.company): r for r in untailored.experience}
        for ri, role in enumerate(doc.experience):
            full = originals.get((role.title, role.company))
            if not full: continue
            for b in [x for x in full.bullets if x not in role.bullets and re.search(r'\d', x)]:
                trial = doc.model_copy(deep=True)
                bl = trial.experience[ri].bullets
                if len(bl) >= MAX_BULLETS: bl[-1] = b
                else: bl.append(b)
                m = std.measure(trial, job)
                if m['score'] > after['score']:
                    doc, after = trial, m
                    tailoring.setdefault('restored_bullets', []).append(dict(role=role.title, bullet=b, reason='Kept because it shows a measured result'))
            if after['score'] >= before['score']: break
    fixes = std.evidence_backed_fixes(after, doc, relevance, job['title'] + '\n' + job['description'])
    if fixes:
        doc.skills = doc.skills + [f['skill'] for f in fixes]
    title = std.clean_title(job['title'])
    if title and not doc.headline:
        # Resume.io-style professional title under the name: the role applied
        # for plus three of the candidate's own skills that matter most here.
        top = [x[:1].upper() + x[1:] for x in doc.skills if len(x) <= 22 and relevance(x) > 0][:3]
        doc.headline = ' · '.join([title] + top)
        fixes.append(dict(skill='Headline: ' + doc.headline, evidence='The job title and your Skills section', reason='A title under your name shows the fit at a glance; edit it if it doesn’t describe you'))
    # Harvard / Resume.io: newest first, current roles on top.
    doc.experience.sort(key=lambda r: (r.end.strip() == '', r.end or '9999', r.start or ''), reverse=True)
    trimmed = fit_one_page(doc, relevance)
    if trimmed: tailoring['trimmed_for_one_page'] = trimmed
    if fixes: tailoring['applied_fixes'] = fixes
    after = std.measure(doc, job)
    return doc, dict(before=std.summary(before), after=std.summary(after))

def fit_one_page(doc, relevance):
    """Harvard: one page for bachelor's/master's candidates. Trim the least
    relevant content until the export fits; never rewrite anything."""
    removed = []
    for _ in range(40):
        if guide.pages(doc, doc.template) <= 1: break
        projects = next((x for x in doc.extras if x.key == 'projects' and x.items), None)
        floor = lambda i: 2 if i == 0 else 1
        cands = [(relevance(b), i, b) for i, r in enumerate(doc.experience) for b in r.bullets if len(r.bullets) > floor(i)]
        if projects and len(projects.items) > 1:
            it = min(projects.items, key=relevance); projects.items.remove(it); removed.append(dict(kind='project', text=it)); continue
        if cands:
            _, i, b = min(cands, key=lambda c: (c[0], -c[1]))
            doc.experience[i].bullets.remove(b); removed.append(dict(kind='bullet', role=doc.experience[i].title, text=b)); continue
        if len(doc.skills) > 10:
            removed.append(dict(kind='skill', text=doc.skills.pop())); continue
        old = [r for r in doc.experience[1:] if r.end]
        if old:
            r = min(old, key=lambda r: relevance(r.title + ' ' + ' '.join(r.bullets)))
            doc.experience.remove(r); removed.append(dict(kind='role', text=f'{r.title} · {r.company}')); continue
        break
    return removed

class Fix(BaseModel):
    original: str = ''
    proposed: str = ''
    add_skill: str = ''

@router.post('/drafts/{did}/fix')
def apply_fix(did: str, req: Fix):
    """Apply one ResumeIQ suggestion to the draft. The user chose it; the
    review still flags any new wording for their confirmation."""
    d = get('draft', did)
    doc = document.ResumeDoc(**d['doc'])
    norm = lambda t: re.sub(r'\W+', ' ', (t or '').lstrip('-• ').lower()).strip()
    if req.add_skill:
        if req.add_skill.lower() not in {x.lower() for x in doc.skills}:
            doc.skills.append(req.add_skill)
    else:
        if not req.original.strip() or not req.proposed.strip(): raise HTTPException(400, 'Nothing to change')
        if re.search(r'\[[^\]]+\]', req.proposed): raise HTTPException(400, 'Replace the [brackets] with real detail first')
        target, done = norm(req.original), False
        for role in doc.experience:
            for i, b in enumerate(role.bullets):
                if norm(b) == target:
                    role.bullets[i] = req.proposed.strip(); done = True
        if norm(doc.summary) == target:
            doc.summary = req.proposed.strip(); done = True
        if not done: raise HTTPException(404, 'That line is no longer on this draft')
    d['doc'] = doc.model_dump(); d['approved_hash'] = None
    d['history'].append(dict(action='fix_applied', fix=req.model_dump(), at=now()))
    return save('draft', d)

STOP = set('''a an and are as at be by for from has have in into is it its of on or our that the their this to we will with you your who what
able across all also any work working team teams role job position candidate candidates experience years year strong ability skills
including include includes such using use used well within new other must should preferred required plus etc both more than'''.split())
MAX_BULLETS = 4
MIN_BULLETS = 2
MAX_SKILLS = 14
ROLE_FLOOR = 3

def relevance_scorer(analysis, job):
    """Score text by matched requirement terms (weighted) plus posting vocabulary."""
    terms = {m.requirement.skill for m in analysis.matches if m.matched and m.requirement.skill}
    words = re.findall(r"[a-z][a-z+#.\-]{2,}", (job['title'] + ' ' + job['description']).lower())
    freq = {}
    for w in words:
        w = w.strip('.-')
        if w and w not in STOP: freq[w] = freq.get(w, 0) + 1
    vocab = {w for w, _ in sorted(freq.items(), key=lambda kv: -kv[1])[:60]}
    def relevance(text):
        hits = sum(bool(re.search(r'(?<!\w)' + re.escape(t) + r'(?!\w)', text, re.I)) for t in terms)
        toks = {t.strip('.-') for t in re.findall(r"[a-z][a-z+#.\-]{2,}", text.lower())}
        return 3 * hits + len(toks & vocab)
    return relevance

def select_relevant(doc, relevance):
    """Keep the roles that strengthen this application and their strongest bullets.
    Roles are kept in chronological order; nothing is rewritten."""
    kept, dropped = [], []
    scored = []
    for role in doc.experience:
        # Relevance first; on ties prefer bullets with a measured result.
        bullets = sorted(role.bullets, key=lambda b: (relevance(b), bool(re.search(r'\d', b))), reverse=True)
        top = [b for b in bullets if relevance(b) > 0][:MAX_BULLETS]
        top += [b for b in bullets if b not in top][:max(0, MIN_BULLETS - len(top))]
        score = relevance(role.title + ' ' + role.company) + sum(relevance(b) for b in top)
        scored.append((role, top, score, len(role.bullets)))
    best = max((s for _, _, s, _ in scored), default=0)
    # A role earns its place when it overlaps the posting. Current roles stay:
    # dropping them would open an unexplained gap in the present.
    keep = lambda role, score: score >= ROLE_FLOOR or score == best or not role.end
    for role, top, score, total in scored:
        if keep(role, score):
            role.bullets = top
            kept.append(dict(title=role.title, company=role.company, score=score, bullets_kept=len(top), bullets_total=total))
        else:
            dropped.append(dict(title=role.title, company=role.company, score=score))
    doc.experience = [r for r, _, s, _ in scored if keep(r, s)]
    return dict(kept_roles=kept, dropped_roles=dropped)

def best_sentences(text, relevance, n):
    sents = [s.strip() for s in re.split(r'(?<=[.!?])\s+|\n', text) if 40 <= len(s.strip()) <= 260 and not s.strip().startswith(('-', '•'))]
    ranked = sorted(sents, key=relevance, reverse=True)
    return [s for s in ranked[:n] if relevance(s) > 0]

def select_projects(cross, sources, doc, relevance, limit=3):
    """Verbatim lines from verified supporting sources that match this job."""
    present = {re.sub(r'\W+', ' ', x.lower()).strip() for x in document.to_text(document.render_lines(doc)).splitlines()}
    ids = {s['id'] for s in sources}
    seen, out = set(), []
    quotes = [q for e in cross if e['source_id'] in ids for q in e['quotes']]
    for q in sorted(dict.fromkeys(quotes), key=relevance, reverse=True):
        key = re.sub(r'\W+', ' ', q.lower()).strip()
        if len(q) > 300 or key in present or key in seen or relevance(q) <= 0 or not prose(q): continue
        seen.add(key); out.append(q.strip(' -•'))
        if len(out) >= limit: break
    return out

def prose(line):
    """Reject PDF table/heading fragments; keep sentence-like lines."""
    words = line.split()
    letters = [c for c in line if c.isalpha()]
    upper = sum(c.isupper() for c in letters) / max(1, len(letters))
    return len(words) >= 8 and upper < 0.2 and sum(w.isdigit() for w in words) <= 1 and line.strip()[0].isupper() and line.rstrip().endswith('.')

def export_name(doc, job, fmt):
    part = lambda s: re.sub(r'[^A-Za-z0-9]+', '_', s or '').strip('_')
    return '_'.join(p for p in (part(doc.name) or 'Resume', part(job.get('employer')), part(job.get('title'))[:60]) if p) + '.' + fmt

@router.get('/drafts/{did}')
def draft(did: str): return get('draft',did)

class Edit(BaseModel):
    doc: document.ResumeDoc

@router.put('/drafts/{did}')
def edit(did: str, req: Edit):
    d=get('draft',did)
    if req.doc.template not in export.TEMPLATES or req.doc.layout not in document.LAYOUT_ORDER: raise HTTPException(400,'Unknown template or layout')
    d['doc']=req.doc.model_dump(); d['approved_hash']=None
    d['history'].append(dict(action='edited',at=now())); d.pop('stale',None)
    return save('draft',d)

def review(d):
    lines=document.render_lines(document.ResumeDoc(**d['doc']))
    source_text='\n'.join(get('source',s)['text'] for s in d['source_ids'])
    norm=lambda s: re.sub(r'\W+',' ',s.lower()).strip()
    corpus=norm(source_text)
    backed={x.lower() for x in d.get('evidence_backed',[])}
    ungrounded=[]
    for kind,text in lines:
        if kind in {'heading','role','contact'}: continue
        pieces=text.split(', ') if kind=='plain' and text==', '.join(d['doc']['skills']) else [text]
        for piece in pieces:
            if norm(piece) and norm(piece) not in corpus and piece.lower() not in backed: ungrounded.append(piece)
    def leaves(value):
        if isinstance(value,dict):
            for key,item in value.items():
                if key not in {'layout','template','key','kind','heading'}: yield from leaves(item)
        elif isinstance(value,list):
            for item in value: yield from leaves(item)
        elif isinstance(value,str) and value.strip(): yield value
    baseline={norm(v) for v in leaves(d.get('baseline_doc',{}))}
    for value in leaves(d['doc']):
        if norm(value) not in baseline and norm(value) not in corpus and value not in ungrounded and value.lower() not in backed: ungrounded.append(value)
    return dict(text=document.to_text(lines), preview_html=document.to_html(lines,d['doc']['template']),unsupported_or_reworded=ungrounded,eligibility_review=d['eligibility_review'],mandatory_missing=d['analysis']['score']['mandatory_missing'],source_verified=all(get('source',s)['verified'] for s in d['source_ids']),standards=current_standards(d),evidence_backed_additions=d.get('tailoring',{}).get('applied_fixes',[]))

def current_standards(d):
    """Re-measure the draft as it stands now (edits change the result)."""
    if d.get('document_type') != 'resume': return None
    m = std.measure(document.ResumeDoc(**d['doc']), get('job', d['job_id']))
    before = (d.get('standards') or {}).get('before')
    job = get('job', d['job_id']); ref = job['title'] + '\n' + job['description'] + '\n' + document.to_text(document.render_lines(document.ResumeDoc(**d['doc'])))
    for x in m['suggestions']:
        if x.get('add_skill'): x['add_skill'] = std.display_skill(x['add_skill'], ref)
    fixes = [dict(**std.plain_fix(x), **{k: x.get(k) for k in ('original','proposed','add_skill','metric_question','source_evidence','example')}) for x in m['suggestions']]
    order = {'Do first': 0, 'Recommended': 1, 'Nice to have': 2}
    fixes.sort(key=lambda f: (not f['apply'], order[f['priority']]))
    return dict(before=before, after=std.summary({k: v for k, v in m.items() if k != 'suggestions'}), fixes=fixes)

@router.get('/drafts/{did}/review')
def quality(did: str): return review(get('draft',did))

class Approval(BaseModel):
    confirm_facts: bool
    confirm_eligibility_review: bool
    confirm_edits: bool = False

@router.post('/drafts/{did}/approve')
def approve(did: str, req: Approval):
    d=get('draft',did); q=review(d)
    if not q['source_verified'] or not req.confirm_facts or not req.confirm_eligibility_review or (q['unsupported_or_reworded'] and not req.confirm_edits):
        raise HTTPException(409,'Verify sources and explicitly review facts, eligibility and edited wording')
    d['approved_hash']=digest(json.dumps(d['doc'],sort_keys=True)); d['history'].append(dict(action='review_approved',at=now(),review=q,confirmations=req.model_dump()))
    return save('draft',d)

@router.get('/drafts/{did}/export/{fmt}')
def download(did: str, fmt: Literal['txt','docx','pdf']):
    d=get('draft',did)
    if d['approved_hash'] != digest(json.dumps(d['doc'],sort_keys=True)) or not review(d)['source_verified']: raise HTTPException(409,'Review and approve this version first')
    doc=document.ResumeDoc(**d['doc']); lines=document.render_lines(doc)
    data={'txt':lambda:document.to_text(lines).encode(), 'docx':lambda:export.to_docx(lines,template=doc.template),'pdf':lambda:document.to_pdf(lines,template=doc.template)}[fmt]()
    job=get('job',d['job_id']); name=export_name(doc,job,fmt)
    from . import accounts
    out_dir=accounts.output_root()/name.rsplit('.',1)[0]
    out_dir.mkdir(parents=True,exist_ok=True); (out_dir/name).write_bytes(data)
    d['history'].append(dict(action='export',format=fmt,sha256=hashlib.sha256(data).hexdigest(),path=str(out_dir/name),at=now())); save('draft',d)
    return Response(data,media_type={'txt':'text/plain','docx':'application/vnd.openxmlformats-officedocument.wordprocessingml.document','pdf':'application/pdf'}[fmt],headers={'Content-Disposition':f'attachment; filename="{name}"'})

class Track(BaseModel):
    draft_id: str

@router.post('/applications')
def track(req: Track):
    d=get('draft',req.draft_id); job=get('job',d['job_id'])
    existing=next((a for a in records('application') if a['job_id']==job['id']),None)
    if existing:
        if existing['draft_id']!=d['id']:
            existing['draft_id']=d['id']; existing['history'].append(dict(action='resume_changed',at=now())); save('application',existing)
        return existing
    a=save('application',dict(id=ident(),draft_id=d['id'],job_id=job['id'],employer=job['employer'],title=job['title'],compensation=job['compensation'],deadline=job['deadline'],url=job.get('url',''),status='draft',history=[dict(action='created',at=now())]))
    from . import assistant; assistant.sync_app_reminders(a)
    return a

@router.get('/applications')
def applications(): return records('application')

class Status(BaseModel):
    status: Literal['draft','ready','submitted','screening','assessment','interview','final_round','offer','accepted','declined','rejected','withdrawn','no_response']
    note: str = ''
    confirm_manual_submission: bool = False
    event_at: str = ''   # interview / assessment / offer-reply date when relevant

@router.patch('/applications/{aid}')
def status(aid: str, req: Status):
    a=get('application',aid); d=get('draft',a['draft_id'])
    if req.status in {'ready','submitted'}:
        if d['approved_hash'] != digest(json.dumps(d['doc'],sort_keys=True)) or not review(d)['source_verified']: raise HTTPException(409,'Approve current resume first')
    if req.status=='submitted' and not req.confirm_manual_submission: raise HTTPException(409,'Confirm that you manually submitted the application')
    a['status']=req.status; a['history'].append(dict(action=req.status,note=req.note,at=now(),resume_hash=d['approved_hash'],**({'event_at':req.event_at} if req.event_at else {})))
    if req.status=='submitted' and not a.get('applied_at'): a['applied_at']=now()[:10]
    if req.event_at:
        key={'screening':'screen_at','assessment':'assessment_due','interview':'interview_at','final_round':'interview_at','offer':'offer_deadline'}.get(req.status)
        if key: a[key]=req.event_at
    a=save('application',a)
    from . import assistant; assistant.sync_app_reminders(a)
    return a

class PublicJob(BaseModel):
    url: str

@router.post('/jobs/public-url')
def public_job(req: PublicJob):
    """Import public Greenhouse/Lever postings only; no arbitrary URL fetching."""
    from urllib.parse import urlparse
    from html import unescape
    import httpx
    u=urlparse(req.url)
    if u.scheme!='https' or u.username or u.password or u.port not in (None,443): raise HTTPException(400,'Use an HTTPS public posting URL')
    parts=[p for p in u.path.split('/') if p]
    if u.hostname in {'boards.greenhouse.io','job-boards.greenhouse.io'} and len(parts)==3 and parts[1]=='jobs' and re.fullmatch(r'[A-Za-z0-9_-]+',parts[0]) and parts[2].isdigit():
        target=f'https://boards-api.greenhouse.io/v1/boards/{parts[0]}/jobs/{parts[2]}'
        provider='greenhouse'
    elif u.hostname=='jobs.lever.co' and len(parts)==2 and all(re.fullmatch(r'[A-Za-z0-9_-]+',p) for p in parts):
        target=f'https://api.lever.co/v0/postings/{parts[0]}/{parts[1]}'
        provider='lever'
    else: raise HTTPException(400,'Supported URLs: public Greenhouse or Lever postings. For other sites, paste the description.')
    try:
        with httpx.Client(timeout=15,follow_redirects=False,trust_env=False) as client:
            with client.stream('GET',target) as response:
                response.raise_for_status()
                chunks=[]; size=0
                for chunk in response.iter_bytes():
                    size+=len(chunk)
                    if size>1024*1024: raise HTTPException(413,'Posting exceeds 1 MB')
                    chunks.append(chunk)
        data=json.loads(b''.join(chunks))
        if provider=='greenhouse':
            title=data['title']; content=data['content']; employer=parts[0]
        else:
            title=data['text']; employer=parts[0]; content=data.get('descriptionPlain','')+'\n'+'\n'.join(x.get('text','')+'\n'+x.get('content','') for x in data.get('lists',[]))+'\n'+data.get('additionalPlain','')
        content=unescape(content)
        content=re.sub(r'<(?:br\s*/?|/p|/li|/div|/h[1-6])\s*>','\n',content,flags=re.I)
        content=unescape(re.sub(r'<[^>]+>','',content))
        return import_job(Job(title=title,employer=employer,description=content,url=req.url))
    except (httpx.HTTPError,ValueError,KeyError,TypeError):
        raise HTTPException(422,'Public API import failed. Paste the job description instead.')
