"""Keep every output aligned with what the user tells CareerOS about themselves.

* Profile updates: small, user-attested additions (a skill, a role, an
  achievement with a number, a certification, a project, a location or date
  correction). Each must be confirmed true before it is used.
* Effective base: the verified base resume with confirmed updates merged in,
  stored as a derived vault source so tailoring and review stay grounded.
* Sync: when the vault changes, rebuild unapproved, unedited resume drafts and
  cover letters in place; flag approved or hand-edited ones as "update
  available" instead of overwriting; add new vault facts to academic CVs
  without touching anything the user wrote.
* Career path: what the vault proves, which paths it supports, how the tracked
  jobs line up, and the skills those jobs ask for that the vault doesn't show.
"""
from __future__ import annotations

import contextvars
import os
import re
import threading
from collections import Counter
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import career as c
from . import document

router = APIRouter(prefix='/api/career')

# ------------------------------------------------------------------ profile updates

class Update(BaseModel):
    type: Literal['skill', 'role', 'achievement', 'role_detail', 'certification', 'education', 'project']
    title: str = ''            # role title / certification / degree / project name / skill
    org: str = ''              # employer, issuer or school
    location: str = ''
    start: str = ''            # "Jan 2024"
    end: str = ''              # "" = Present
    text: str = ''             # bullet, project description, or comma-separated skills
    role: str = ''             # for achievement / role_detail: existing role title
    confirmed: bool = False


@router.post('/updates')
def add_update(req: Update):
    if not req.confirmed:
        raise HTTPException(409, 'Confirm that this is accurate before adding it')
    if req.type in ('skill', 'achievement', 'project') and not req.text.strip():
        raise HTTPException(400, 'Add the text first')
    if req.type in ('role', 'certification', 'education') and not req.title.strip():
        raise HTTPException(400, 'Add a title first')
    if req.type in ('achievement', 'role_detail') and not req.role.strip():
        raise HTTPException(400, 'Pick the role this belongs to')
    rec = c.save('update', dict(id=c.ident(), **req.model_dump(), created_at=c.now()))
    trigger('profile update: ' + req.type)
    return rec


@router.get('/updates')
def list_updates():
    return sorted(c.records('update'), key=lambda u: u['created_at'])


@router.delete('/updates/{uid}')
def remove_update(uid: str):
    c.get('update', uid)
    with c.db() as con:
        con.execute('DELETE FROM records WHERE id=? AND kind=?', (uid, 'update'))
    trigger('profile update removed')
    return dict(ok=True)


HEAD = {
    'skills': r'(technical\s+)?skills|core competencies',
    'experience': r'(professional\s+|relevant\s+|work\s+)?experience|employment( history)?',
    'education': r'education',
    'certifications': r'certifications?|licenses?( & certifications)?',
    'projects': r'(selected\s+)?projects',
}


def _find(lines, key):
    for i, ln in enumerate(lines):
        if re.fullmatch(HEAD[key], ln.strip(), re.I):
            return i
    return -1


def _section_end(lines, start):
    for j in range(start + 1, len(lines)):
        if any(re.fullmatch(p, lines[j].strip(), re.I) for p in HEAD.values()) or re.fullmatch(r'[A-Z][A-Za-z &]{2,40}', lines[j].strip()) and lines[j].strip().lower() in ('professional summary', 'summary'):
            return j
    return len(lines)


def _ensure(lines, key, title):
    i = _find(lines, key)
    if i < 0:
        lines += ['', title]
        i = len(lines) - 1
    return i


def _role_header(lines, role):
    want = role.lower().strip()
    for i, ln in enumerate(lines):
        if '|' in ln and not ln.lstrip().startswith('-') and want and want in ln.lower():
            return i
    return -1


def compose(base: str, updates: list[dict]) -> str:
    lines = base.splitlines()
    for u in updates:
        t = u['type']
        if t == 'skill':
            i = _ensure(lines, 'skills', 'Skills')
            j = next((k for k in range(i + 1, len(lines)) if lines[k].strip()), None)
            have = {s.strip().lower() for s in (lines[j] if j is not None and j < _section_end(lines, i) else '').split(',')}
            new = [s.strip() for s in u['text'].split(',') if s.strip() and s.strip().lower() not in have]
            if not new:
                continue
            if j is not None and j < _section_end(lines, i):
                lines[j] = lines[j].rstrip() + ', ' + ', '.join(new)
            else:
                lines.insert(i + 1, ', '.join(new))
        elif t == 'role':
            i = _ensure(lines, 'experience', 'Experience')
            hdr = ' | '.join(x for x in (u['title'], u['org'], u['location'], f"{u['start']} - {u['end'] or 'Present'}" if u['start'] else '') if x)
            block = [hdr] + ['- ' + b.strip().lstrip('-• ') for b in u['text'].splitlines() if b.strip()] + ['']
            lines[i + 1:i + 1] = block
        elif t == 'achievement':
            h = _role_header(lines, u['role'])
            if h < 0:
                continue
            k = h + 1
            while k < len(lines) and lines[k].lstrip().startswith('-'):
                k += 1
            lines.insert(k, '- ' + u['text'].strip().lstrip('-• '))
        elif t == 'role_detail':
            h = _role_header(lines, u['role'])
            if h < 0:
                continue
            parts = [p.strip() for p in lines[h].split('|')]
            dated = [p for p in parts if re.search(r'(19|20)\d{2}', p)]
            core = [p for p in parts if p not in dated]
            title_org = core[:2]
            loc = u['location'].strip() or (core[2] if len(core) > 2 else '')
            dates = f"{u['start']} - {u['end'] or 'Present'}" if u['start'] else (dated[0] if dated else '')
            lines[h] = ' | '.join(x for x in title_org + [loc, dates] if x)
        elif t == 'certification':
            i = _ensure(lines, 'certifications', 'Certifications')
            lines.insert(_section_end(lines, i), ' '.join(x for x in (u['title'], f"({u['org']})" if u['org'] else '', u['start']) if x).replace(' (', ', ').replace(')', ''))
        elif t == 'education':
            i = _ensure(lines, 'education', 'Education')
            lines.insert(i + 1, ', '.join(x for x in (u['title'], u['org'], u['location'], u['start'] + (' - ' + u['end'] if u['end'] else '') if u['start'] else '') if x))
        elif t == 'project':
            i = _ensure(lines, 'projects', 'Projects')
            lines.insert(_section_end(lines, i), '- ' + ((u['title'] + ': ') if u['title'] else '') + u['text'].strip())
    return '\n'.join(lines).strip() + '\n'


def _base_source():
    srcs = [s for s in c.records('source') if s['verified'] and not s.get('derived')]
    pref = [s for s in srcs if s['kind'] == 'resume' and len(s['text']) > 200]
    pref.sort(key=lambda s: (s['label'].lower().startswith('master'), s.get('reviewed_at') or s['created_at']), reverse=True)
    return pref[0] if pref else next((s for s in srcs if s['kind'] == 'linkedin' and len(s['text']) > 200), None)


def effective_base():
    """The verified base resume with the user's confirmed updates merged in."""
    base = _base_source()
    if not base:
        return None
    ups = list_updates()
    if not ups:
        return base
    text = compose(base['text'], ups)
    existing = next((s for s in c.records('source') if s.get('derived')), None)
    rec = existing or dict(id=c.ident(), created_at=c.now())
    rec.update(label='Base resume + your profile updates', kind=base['kind'], text=text, sha256=c.digest(text), verified=True,
               derived=True, origin=base['id'], update_ids=[u['id'] for u in ups], reviewed_at=c.now(),
               note='Built automatically from your verified base resume and the updates you confirmed as accurate.')
    return c.save('source', rec)


def evidence_ids(base_id):
    return [s['id'] for s in c.records('source') if s['verified'] and not s.get('derived') and s['id'] != base_id
            and s['kind'] in ('portfolio', 'website', 'github')]


# ------------------------------------------------------------------ sync

_STATUS: dict[str, dict] = {}


def _st():
    return _STATUS.setdefault(str(c.db_path()), dict(running=False, total=0, done=0, last=None, pending=False, reason=''))
LOCK = threading.Lock()


def _user_touched(d):
    return bool(d.get('approved_hash')) or any(h.get('action') in ('edited', 'fix_applied') for h in d.get('history', []))


def _rebuild_into(old, base, ev):
    new = c.build(old['job_id'], c.Build(resume_source_id=base['id'], evidence_source_ids=ev))
    with c.db() as con:
        con.execute('DELETE FROM records WHERE id=?', (new['id'],))
    new['id'] = old['id']
    new['created_at'] = old['created_at']
    new['history'] = old['history'] + [dict(action='synced_with_vault', at=c.now())]
    return c.save('draft', new)


def run_sync(reason=''):
    from . import letters, unistudio
    with LOCK:
        _st().update(running=True, done=0, reason=reason)
        log = dict(id=c.ident(), at=c.now(), reason=reason, drafts_updated=[], drafts_flagged=[], letters_updated=[], letters_flagged=[], cv_added=0)
        try:
            base = effective_base()
            if not base:
                return
            ev = evidence_ids(base['id'])
            want = {base['id']: base['sha256'], **{i: c.get('source', i)['sha256'] for i in ev}}
            apps = c.records('application')
            _st()['total'] = len(apps)
            for a in apps:
                d = c.get('draft', a['draft_id'])
                changed = False
                if d.get('source_hashes') != want and d.get('document_type', 'resume') == 'resume':
                    if _user_touched(d):
                        d['stale'] = dict(reason='Your career vault has new information', at=c.now())
                        c.save('draft', d)
                        log['drafts_flagged'].append(a['employer'])
                    else:
                        d = _rebuild_into(d, base, ev)
                        changed = True
                        log['drafts_updated'].append(a['employer'])
                lid = a.get('letter_id')
                if lid and changed:
                    try:
                        l = c.get('letter', lid)
                    except HTTPException:
                        l = None
                    if l:
                        untouched = not l.get('approved_hash') and l['doc']['paragraphs'] == l.get('generated') and not l['doc'].get('recipient')
                        if untouched:
                            nd = letters.build_letter(c.get('job', a['job_id']), d)
                            l['doc'] = nd.model_dump()
                            l['generated'] = list(nd.paragraphs)
                            l['history'].append(dict(action='synced_with_vault', at=c.now()))
                            log['letters_updated'].append(a['employer'])
                        else:
                            l['stale'] = dict(reason='Your resume for this job changed', at=c.now())
                            log['letters_flagged'].append(a['employer'])
                        c.save('letter', l)
                _st()['done'] += 1
            for cv in c.records('cv'):
                log['cv_added'] += merge_cv(cv)
            snapshot(log)
        finally:
            log['finished'] = c.now()
            c.save('sync_log', log)
            _st().update(running=False, last=log)


def merge_cv(rec) -> int:
    """Add vault facts the CV doesn't have yet; never change what the user wrote."""
    from . import unistudio
    try:
        fresh = unistudio.build_from_vault(rec['doc'].get('target', ''))
    except HTTPException:
        return 0
    doc = unistudio.CVDoc(**rec['doc'])
    secs = {s.key: s for s in doc.sections}
    added = 0
    for fs in fresh.sections:
        s = secs.get(fs.key)
        if not s:
            doc.sections.append(fs)
            added += len(fs.entries) + len(fs.items)
            continue
        have = {(e.title.lower(), e.org.lower()) for e in s.entries}
        for e in fs.entries:
            if (e.title.lower(), e.org.lower()) not in have:
                s.entries.append(e)
                added += 1
        if fs.key in ('skills', 'certifications', 'projects'):
            low = {i.lower() for i in s.items}
            for i in fs.items:
                if i.lower() not in low:
                    s.items.append(i)
                    added += 1
        s.entries.sort(key=lambda e: unistudio._date_key(e.dates), reverse=True)
    for f in ('location', 'phone', 'email', 'linkedin', 'website'):
        if not getattr(doc, f) and getattr(fresh, f):
            setattr(doc, f, getattr(fresh, f))
            added += 1
    if added:
        rec['doc'] = doc.model_dump()
        rec['updated_at'] = c.now()
        c.save('cv', rec)
    return added


def trigger(reason=''):
    """Run a sync in the background (coalescing bursts of changes)."""
    if os.environ.get('CAREEROS_AUTOSYNC', '1') == '0':
        return
    if _st()['running']:
        _st()['pending'] = True
        return

    def work():
        run_sync(reason)
        while _st().pop('pending', False):
            _st()['pending'] = False
            run_sync('more changes')
        _st()['pending'] = False
    ctx = contextvars.copy_context()   # keep the active profile in the worker
    threading.Thread(target=ctx.run, args=(work,), daemon=True).start()


@router.get('/sync/status')
def sync_status():
    return dict(running=_st()['running'], total=_st()['total'], done=_st()['done'], reason=_st()['reason'],
                last=_st()['last'] or next(iter(sorted(c.records('sync_log'), key=lambda l: l['at'], reverse=True)), None))


@router.post('/sync')
def sync_now():
    if os.environ.get('CAREEROS_AUTOSYNC', '1') == '0':
        run_sync('manual')
        return sync_status()
    trigger('manual')
    return sync_status()


@router.post('/drafts/{did}/rebuild')
def rebuild_draft(did: str):
    """User-requested refresh of a flagged draft (clears approval and edits)."""
    d = c.get('draft', did)
    base = effective_base()
    if not base:
        raise HTTPException(409, 'Verify a base resume in the vault first')
    return _rebuild_into(d, base, evidence_ids(base['id']))


@router.post('/letters/{lid}/rebuild')
def rebuild_letter(lid: str):
    from . import letters
    l = c.get('letter', lid)
    nd = letters.build_letter(c.get('job', l['job_id']), c.get('draft', l['draft_id']))
    keep = {k: l['doc'].get(k, '') for k in ('recipient', 'recipient_title', 'salutation', 'template')}
    l['doc'] = {**nd.model_dump(), **{k: v for k, v in keep.items() if v}}
    l['generated'] = list(nd.paragraphs)
    l['approved_hash'] = None
    l.pop('stale', None)
    l['history'].append(dict(action='rebuilt', at=c.now()))
    return c.save('letter', l)


# ------------------------------------------------------------------ career path

TRACKS = {
    'Software engineering': ['react', 'typescript', 'javascript', 'node', 'postgresql', 'sql', 'rest apis', 'frontend', 'backend', 'full-stack',
                             'supabase', 'testing', 'git', 'aws', 'cloud', 'mobile', 'edge functions', 'migrations', 'payments'],
    'AI & machine learning': ['python', 'tensorflow', 'pytorch', 'machine learning', 'classification', 'object detection', 'llm', 'large language',
                              'retrieval-augmented generation', 'rag', 'intelligent agents', 'agents', 'nlp', 'model', 'orchestration', 'computer vision'],
    'Cybersecurity': ['cybersecurity', 'security', 'compliance', 'network', 'routers', 'switches', 'encryption', 'role-based access', 'access control',
                      'incident', 'risk', 'firewall', 'siem', 'vulnerability', 'data security', 'identity'],
    'Data & analytics': ['sql', 'data quality', 'reporting', 'analysis', 'analytics', 'dashboard', 'excel', 'database', 'visualization', 'statistics',
                         'data-driven', 'postgresql', 'python', 'spreadsheet'],
    'Product & entrepreneurship': ['product', 'go-to-market', 'strategy', 'partnerships', 'team', 'roadmap', 'stakeholders', 'brand', 'founder',
                                   'operations', 'business development', 'marketplace', 'launch'],
    'IT & systems support': ['troubleshooting', 'hardware', 'technical support', 'operating systems', 'network infrastructure', 'routers', 'switches',
                             'wireless', 'installed', 'configured', 'backups', 'downtime'],
    'Research & teaching': ['research', 'tutor', 'teaching', 'mentored', 'workshops', 'study', 'models', 'experiment', 'publication', 'academic',
                            'classification', 'validated'],
}
NOT_SKILL = {'associate', 'bachelor', 'master', 'degree', 'phd', 'doctorate', 'diploma', 'experience', 'years', 'communication',
             'english', 'team', 'collaboration'}


def _has(term, text):
    return re.search(r'(?<![\w-])' + re.escape(term) + r'(?![\w-])', text, re.I)


def vault_text():
    parts = [s['text'] for s in c.records('source') if s['verified'] and not s.get('derived')]
    parts += [' '.join(str(u.get(k, '')) for k in ('title', 'org', 'text')) for u in c.records('update')]
    return '\n'.join(parts)


def _example(term, text):
    for sent in re.split(r'(?<=[.!?])\s+|\n', text):
        if _has(term, sent) and 30 <= len(sent) <= 220:
            return sent.strip(' -•')
    return ''


def _job_text(j):
    return j['title'] + ' ' + j['description']


def _job_track(j):
    t = _job_text(j)
    hits = {n: sum(bool(_has(x, t)) for x in terms) for n, terms in TRACKS.items()}
    best = max(hits, key=hits.get)
    return best if hits[best] else None


def _vocab():
    from . import taxonomy
    canon = set(taxonomy.SYNONYMS) | {taxonomy.canonicalize(t) or t for ts in TRACKS.values() for t in ts}
    return {v for v in canon if len(v) > 2 and v.lower() not in NOT_SKILL and v.lower() not in taxonomy.SOFT_SKILLS}


def _shown(term, text):
    from . import taxonomy
    names = {term} | set(taxonomy.synonyms_of(term) if term in taxonomy.SYNONYMS else [])
    return any(_has(n, text) for n in names)


def path_report():
    from . import taxonomy
    text = vault_text()
    jobs = c.records('job')
    apps = {a['job_id']: a for a in c.records('application')}
    assigned = {j['id']: _job_track(j) for j in jobs}
    tracks = []
    for name, terms in TRACKS.items():
        hits = [t for t in terms if _has(t, text)]
        tracks.append(dict(name=name, strength=round(len(hits) / len(terms) * 100), shown=hits, missing=[t for t in terms if t not in hits],
                           evidence=[dict(term=t, example=_example(t, text)) for t in hits[:4]], jobs=sum(1 for v in assigned.values() if v == name)))
    tracks.sort(key=lambda t: t['strength'] * 0.5 + (t['jobs'] / max(1, len(jobs))) * 100 * 0.5, reverse=True)

    vocab = _vocab()
    gaps, asked = Counter(), Counter()
    aligned = []
    for j in jobs:
        jt = _job_text(j)
        for v in vocab:
            if _has(v, jt) or any(_has(s, jt) for s in (taxonomy.synonyms_of(v) if v in taxonomy.SYNONYMS else [])):
                asked[v] += 1
                if not _shown(v, text):
                    gaps[v] += 1
        a = apps.get(j['id'])
        if not a:
            continue
        try:
            d = c.get('draft', a['draft_id'])
        except HTTPException:
            continue
        st = (d.get('standards') or {}).get('after') or {}
        missing = [v for v in vocab if _has(v, jt) and not _shown(v, text)]
        aligned.append(dict(job_id=j['id'], employer=j['employer'], title=j['title'], track=assigned[j['id']] or 'General',
                            score=st.get('score', d['analysis']['score']['total']), standards=f"{st.get('met', 0)}/{st.get('total', 9)}",
                            must_have_gaps=d['analysis']['score'].get('mandatory_missing', [])[:4], skill_gaps=sorted(missing)[:4],
                            stale=bool(d.get('stale')), draft_id=d['id'], letter_id=a.get('letter_id'), status=a['status']))
    aligned.sort(key=lambda x: (len(x['must_have_gaps']), len(x['skill_gaps']), -x['score']))
    disp = lambda v: taxonomy.display_name(v) if v in taxonomy.SYNONYMS else v
    best_ev = max(tracks, key=lambda t: t['strength'])
    best_jobs = max(tracks, key=lambda t: t['jobs'])
    rec = tracks[0]
    summary = (f"Strongest evidence in your vault: {best_ev['name']} ({best_ev['strength']}% of core skills shown). "
               f"Most of your tracked jobs are {best_jobs['name']} roles ({best_jobs['jobs']} of {len(jobs)}). "
               f"Best overall fit right now: {rec['name']}.")
    next_steps = [dict(skill=disp(g), jobs=n, advice=f'{n} of your {len(jobs)} tracked jobs mention {disp(g)}. If you have used it, add it to your profile '
                                                       f'with an example. If not, a small project using it would close this gap.')
                  for g, n in gaps.most_common(8)]
    snaps = sorted(c.records('path_snapshot'), key=lambda s: s['at'])
    growth = None
    if len(snaps) >= 2:
        a, b = snaps[-2], snaps[-1]
        growth = dict(since=a['at'], new_terms=sorted(set(b['terms']) - set(a['terms'])), score_change=round(b['avg_score'] - a['avg_score'], 1))
    return dict(summary=summary, recommended=rec['name'], tracks=tracks, aligned=aligned[:12], all_aligned=len(aligned), gaps=next_steps,
                in_demand=[dict(skill=disp(v), jobs=n, shown=_shown(v, text)) for v, n in asked.most_common(12)],
                growth=growth, updates=len(c.records('update')))


def snapshot(log=None):
    text = vault_text()
    terms = sorted({t for ts in TRACKS.values() for t in ts if _has(t, text)})
    scores = [((c.get('draft', a['draft_id']).get('standards') or {}).get('after') or {}).get('score', 0) for a in c.records('application')]
    snap = dict(id=c.ident(), at=c.now(), terms=terms, avg_score=round(sum(scores) / len(scores), 1) if scores else 0, reason=(log or {}).get('reason', ''))
    prev = sorted(c.records('path_snapshot'), key=lambda s: s['at'])
    if prev and prev[-1]['terms'] == terms and prev[-1]['avg_score'] == snap['avg_score']:
        return prev[-1]
    return c.save('path_snapshot', snap)


@router.get('/path')
def career_path():
    if not c.records('path_snapshot'):
        snapshot()
    return path_report()


@router.get('/roles')
def role_titles():
    base = effective_base()
    if not base:
        return []
    return [ln.split('|')[0].strip() + ' | ' + ln.split('|')[1].strip() for ln in base['text'].splitlines()
            if ln.count('|') >= 2 and not ln.lstrip().startswith('-') and re.search(r'(19|20)\d{2}|present', ln, re.I)]
