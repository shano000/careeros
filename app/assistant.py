"""CareerOS assistant: free local AI (Ollama), link import, AI resume fixes,
career-path ideas, two chat assistants, reminders and tracker details.

Rules carried over from the rest of CareerOS:
* Nothing is sent anywhere except fetching a link the user pasted.
* The AI never writes facts into the vault. Imported pages land as UNVERIFIED
  sources; AI resume fixes go through the normal /fix endpoint, which flags
  reworded text for the user to confirm; nothing is approved or submitted.
* Chat actions (import a job, tailor + track, set a reminder) are buttons the
  user presses, never things the model does on its own.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from datetime import date, datetime, timedelta, timezone
from typing import Literal
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException, UploadFile, File
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from . import ai_local as ai
from . import career as c
from . import document

router = APIRouter(prefix='/api/career')


def _ai_error(e: Exception):
    if isinstance(e, ai.AIUnavailable):
        raise HTTPException(503, str(e))
    if isinstance(e, ai.FetchError):
        raise HTTPException(422, str(e))
    raise e


# ------------------------------------------------------------------ status

@router.get('/ai/status')
def ai_status():
    s = ai.status()
    s['help'] = ('' if s['running'] and s['installed'] else
                 'Open the Ollama app (free) so the assistant can run.' if not s['running'] else
                 f'Run `ollama pull {ai.MODEL}` once to download the assistant model.')
    return s


# ------------------------------------------------------------------ import from links / files

JOB_HOSTS = ('greenhouse.io', 'lever.co', 'myworkdayjobs.com', 'workday', 'indeed.', 'ziprecruiter.', 'usajobs.gov',
             'glassdoor.', 'smartrecruiters.', 'ashbyhq.com', 'icims.com', 'jobvite.com', 'bamboohr.com', 'workable.com',
             'careers.', 'jobs.', 'monster.', 'dice.com', 'simplyhired.', 'wellfound.com', 'handshake', 'clearancejobs.')


def guess_kind(url: str) -> str:
    u = urlparse(url if re.match(r'https?://', url, re.I) else 'https://' + url)
    host, path = (u.hostname or '').lower(), u.path.lower()
    if host.endswith('github.com'):
        return 'github'
    if host.endswith('linkedin.com'):
        return 'job' if '/jobs/' in path else 'linkedin'
    if any(h in host for h in JOB_HOSTS) or re.search(r'/(jobs?|careers?|positions?|openings?|vacanc|requisition)', path):
        return 'job'
    return 'website'


def _clean_date(s: str) -> str:
    s = (s or '').strip()
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}', s):
        try:
            date.fromisoformat(s)
            return s
        except ValueError:
            return ''
    return ''


DEADLINE_WORDS = re.compile(r'deadline|apply by|applications? (?:are )?due|closing date|closes? on|close date|accepting applications until|'
                            r'open until|expires?|last day to apply|submit by|no later than', re.I)


def trusted_deadline(ai_value: str, text: str) -> str:
    """Small models often mistake the *posted* date for the deadline. Keep it only
    when the posting talks about a deadline and the date is not already past."""
    d = _clean_date(ai_value)
    if not d or d < date.today().isoformat() or not DEADLINE_WORDS.search(text or ''):
        return ''
    return d


def save_job_from_text(text: str, url: str = '', fallback_title: str = '') -> dict:
    """Structure a posting with the local model and save it. The description
    kept is the posting's own text, so matching stays grounded in it."""
    fields = ai.extract_job(text) if text.strip() else {}
    title = (fields.get('title') or fallback_title or 'Untitled job').strip()[:300]
    pay = fields.get('salary') or ''
    job = c.import_job(c.Job(title=title, employer=(fields.get('company') or '').strip()[:300],
                             description=text.strip()[:100000],
                             url=url if url.startswith(('http://', 'https://')) else '',
                             compensation=str(pay)[:200], deadline=trusted_deadline(fields.get('deadline', ''), text)))
    job['ai_fields'] = fields
    job['location'] = fields.get('location', '')
    return c.save('job', job)


class Link(BaseModel):
    url: str = Field(min_length=4, max_length=2000)
    kind: Literal['auto', 'job', 'resume', 'portfolio', 'linkedin', 'website', 'github'] = 'auto'
    label: str = ''
    summarize: bool = True


@router.post('/ai/import-link')
def import_link(req: Link):
    kind = guess_kind(req.url) if req.kind == 'auto' else req.kind
    try:
        if kind == 'job':
            u = urlparse(req.url)
            if u.hostname in {'boards.greenhouse.io', 'job-boards.greenhouse.io', 'jobs.lever.co'}:
                try:
                    job = c.public_job(c.PublicJob(url=req.url))
                    return dict(type='job', job=job, message='Imported through the board’s official API.')
                except HTTPException:
                    pass
            page = ai.fetch_source(req.url)
            if page.get('needs_upload'):
                return dict(type='blocked', message=page['message'])
            if page.get('thin'):
                return dict(type='blocked', message=page['message'])
            job = save_job_from_text(page['text'], page['url'], page.get('title', ''))
            return dict(type='job', job=job, message='Job saved. Check the title, employer and deadline.')
        page = ai.fetch_source(req.url)
        if page.get('needs_upload') or page.get('thin'):
            return dict(type='blocked', message=page['message'])
        src = c.add_source(c.Source(label=(req.label or page.get('title') or urlparse(page['url']).hostname or 'Imported page')[:300],
                                    kind=kind if kind in ('resume', 'portfolio', 'linkedin', 'website', 'github') else 'website',
                                    text=page['text'][:500000], origin=page['url']))
        if req.summarize:
            try:
                src['ai_profile'] = ai.extract_profile(page['text'], page['kind'])
            except ai.AIUnavailable:
                src['ai_profile'] = None
            c.save('source', src)
        return dict(type='source', source=src, message='Added to your vault as “Needs review”. Read it, then mark it verified.')
    except (ai.AIUnavailable, ai.FetchError) as e:
        _ai_error(e)


class PastedJob(BaseModel):
    text: str = Field(min_length=20, max_length=100000)
    url: str = ''


@router.post('/ai/extract-job')
def extract_job_fields(req: PastedJob):
    """Fill the job form from pasted text, without saving."""
    try:
        f = ai.extract_job(req.text)
    except ai.AIUnavailable as e:
        _ai_error(e)
    f['deadline'] = trusted_deadline(f.get('deadline', ''), req.text)
    return f


@router.post('/ai/job-file')
async def job_from_file(file: UploadFile = File(...)):
    """A posting saved as PDF/DOCX/TXT → structured job."""
    from . import extraction
    data = await file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(413, '5 MB maximum')
    text = extraction.extract(data, file.filename or '').text
    if len(text.strip()) < 20:
        raise HTTPException(400, 'No readable text in that file')
    try:
        return save_job_from_text(text, '', (file.filename or '').rsplit('.', 1)[0])
    except ai.AIUnavailable as e:
        _ai_error(e)


# ------------------------------------------------------------------ AI resume fixes

def _norm(t):
    return re.sub(r'\W+', ' ', (t or '').lstrip('-• ').lower()).strip()


@router.post('/drafts/{did}/ai-fixes')
def ai_fixes(did: str):
    d = c.get('draft', did)
    doc = document.ResumeDoc(**d['doc'])
    job = c.get('job', d['job_id'])
    editable = {_norm(b): b for r in doc.experience for b in r.bullets}
    if doc.summary.strip():
        editable[_norm(doc.summary)] = doc.summary
    text = document.to_text(document.render_lines(doc))
    evidence = '\n'.join(c.get('source', s)['text'] for s in d['source_ids'] if _exists('source', s))
    try:
        out = ai.suggest_resume_fixes(text, job['title'] + '\n' + job['description'], evidence)
    except ai.AIUnavailable as e:
        _ai_error(e)
    fixes = []
    for f in out['fixes']:
        orig = editable.get(_norm(f['original']))
        if orig:
            fixes.append(dict(original=orig, proposed=f['suggested'].lstrip('-• ').strip(), why=f.get('why', ''), section=f.get('section', '')))
    d.setdefault('history', []).append(dict(action='ai_fixes_suggested', count=len(fixes), at=c.now()))
    c.save('draft', d)
    return dict(fixes=fixes, dropped=[dict(original=x.get('original', ''), reason=x.get('reason', '')) for x in out['dropped']])


def _exists(kind, ident):
    try:
        c.get(kind, ident)
        return True
    except HTTPException:
        return False


# ------------------------------------------------------------------ career paths (AI)

def vault_text() -> str:
    from . import sync
    return sync.vault_text()


@router.get('/ai/paths')
def cached_paths():
    try:
        return c.get('ai_paths', 'latest')
    except HTTPException:
        return dict(paths=[], at=None)


class PathReq(BaseModel):
    notes: str = Field('', max_length=1500)


@router.post('/ai/paths')
def make_paths(req: PathReq):
    text = vault_text()
    if len(text) < 200:
        raise HTTPException(409, 'Add and verify your resume in the vault first')
    try:
        out = ai.suggest_career_paths(text, req.notes)
    except ai.AIUnavailable as e:
        _ai_error(e)
    paths = [p for p in out.get('paths', []) if isinstance(p, dict) and p.get('title')][:6]
    return c.save('ai_paths', dict(id='latest', paths=paths, notes=req.notes, at=c.now()))


# ------------------------------------------------------------------ reminders

CLOSED = {'accepted', 'declined', 'rejected', 'withdrawn'}
PRE = {'draft', 'ready'}


def _d(s):
    """'YYYY-MM-DD' or 'YYYY-MM-DDTHH:MM' → datetime (local)."""
    s = (s or '').strip()
    if not s:
        return None
    try:
        return datetime.fromisoformat(s[:16]) if 'T' in s else datetime.fromisoformat(s[:10] + 'T09:00')
    except ValueError:
        return None


def _iso(dt: datetime, with_time=False):
    return dt.strftime('%Y-%m-%dT%H:%M') if with_time else dt.strftime('%Y-%m-%d')


def _upsert(key, title, due, category, detail='', app_id=None, active=True, keep_due=False):
    rems = {r.get('key'): r for r in c.records('reminder') if r.get('key')}
    r = rems.get(key)
    if not active:
        if r and not r['done']:
            r.update(done=True, closed_by='status', done_at=c.now())
            c.save('reminder', r)
        return
    if r:
        changed = r['due'] != due and not keep_due
        r.update(title=title, detail=detail, category=category, app_id=app_id)
        if r['done'] and r.get('closed_by') == 'status' and keep_due:
            r.update(done=False, closed_by=None, due=due, notified=False)
        elif changed:
            r.update(due=due, notified=False)
            if r.get('closed_by') != 'user':
                r['done'] = False
        elif r.get('closed_by') == 'status':
            r.update(done=False, closed_by=None)
        c.save('reminder', r)
    else:
        c.save('reminder', dict(id=c.ident(), key=key, title=title, detail=detail, due=due, category=category,
                                app_id=app_id, auto=True, done=False, notified=False, created_at=c.now()))


def sync_app_reminders(a: dict):
    """Keep automatic reminders in step with an application's dates and status."""
    who = f"{a['title']} · {a['employer']}" if a.get('employer') else a['title']
    st, aid, today = a['status'], a['id'], datetime.now()
    live = st not in CLOSED
    dl = _d(a.get('deadline'))
    pre = live and st in PRE and dl is not None
    _upsert(f'{aid}:deadline-soon', f'Deadline in 3 days: {who}', _iso(dl - timedelta(days=3)) if dl else '', 'deadline',
            'Finish, approve and submit this application.', aid, pre and dl - timedelta(days=3) > today - timedelta(days=1))
    _upsert(f'{aid}:deadline', f'Application deadline: {who}', _iso(dl) if dl else '', 'deadline',
            'Last day to apply.', aid, pre)
    applied = _d(a.get('applied_at'))
    fu = _d(a.get('follow_up_at')) or (applied + timedelta(days=7) if applied else None)
    _upsert(f'{aid}:follow-up', f'Follow up: {who}', _iso(fu) if fu else '', 'follow_up',
            'A short, polite check-in with the recruiter or hiring manager.', aid,
            live and fu is not None and st in {'submitted', 'no_response', 'screening'})
    for field, label, cat, lead in (('screen_at', 'Recruiter screen', 'interview', 1), ('interview_at', 'Interview', 'interview', 1),
                                    ('assessment_due', 'Assessment due', 'assessment', 1), ('offer_deadline', 'Offer reply due', 'offer', 2)):
        when = _d(a.get(field))
        has_time = 'T' in (a.get(field) or '')
        active = live and when is not None and (field != 'offer_deadline' or st == 'offer')
        _upsert(f'{aid}:{field}', f'{label}: {who}', _iso(when, has_time) if when else '', cat,
                'Ask the career coach to help you prepare.' if cat == 'interview' else '', aid, active)
        _upsert(f'{aid}:{field}-prep', f'Tomorrow — {label.lower()}: {who}' if lead == 1 else f'{label} in {lead} days: {who}',
                _iso(when - timedelta(days=lead)) if when else '', cat, 'Prepare now.', aid,
                active and when - timedelta(days=lead) > today - timedelta(days=1))
    if a.get('next_step_at'):
        ns = _d(a['next_step_at'])
        _upsert(f'{aid}:next-step', f"{a.get('next_step') or 'Next step'}: {who}", _iso(ns, 'T' in a['next_step_at']) if ns else '',
                'next_step', '', aid, live and ns is not None)


def _monday(d: date):
    return d - timedelta(days=d.weekday())


def refresh_aspect_reminders():
    """Reminders about the rest of the app: vault review, stale documents,
    unapproved drafts, untailored jobs, and a weekly check-in."""
    today = date.today()
    if not _exists('assistant_settings', 'apps_synced'):
        for a in c.records('application'):
            sync_app_reminders(a)
        c.save('assistant_settings', dict(id='apps_synced', at=c.now()))
    srcs = c.records('source')
    unver = [s for s in srcs if not s['verified'] and not s.get('derived')]
    _upsert('aspect:verify', f'Review {len(unver)} vault source{"s" if len(unver) != 1 else ""}', _iso(datetime.now()), 'profile',
            'Read each one and mark it verified so it can be used in resumes.', None, bool(unver), keep_due=True)
    drafts = c.records('draft')
    apps = c.records('application')
    active_drafts = {a['draft_id'] for a in apps if a['status'] in PRE}
    stale = [d for d in drafts if d.get('stale') and d['id'] in active_drafts]
    _upsert('aspect:stale', f'{len(stale)} resume{"s" if len(stale) != 1 else ""} can use your newest profile info', _iso(datetime.now()),
            'resume', 'Open them in Review and choose “Rebuild with latest info”.', None, bool(stale), keep_due=True)
    unapproved = [d for d in drafts if d['id'] in active_drafts and not d.get('approved_hash')]
    _upsert('aspect:approve', f'Approve {len(unapproved)} tailored resume{"s" if len(unapproved) != 1 else ""} before applying',
            _iso(datetime.now()), 'resume', 'Downloads unlock after you review and approve.', None, bool(unapproved), keep_due=True)
    tracked = {a['job_id'] for a in apps}
    old = [j for j in c.records('job') if j['id'] not in tracked and j.get('created_at', '')[:10] <= _iso(datetime.now() - timedelta(days=2))]
    _upsert('aspect:untailored', f'{len(old)} saved job{"s" if len(old) != 1 else ""} not tailored yet', _iso(datetime.now()), 'jobs',
            'Tailor a resume for each one you still want, or delete it.', None, bool(old), keep_due=True)
    wk = _monday(today)
    for r in c.records('reminder'):
        if (r.get('key') or '').startswith('aspect:checkin:') and r['key'] != f'aspect:checkin:{wk.isoformat()}' and not r['done']:
            r.update(done=True, closed_by='status')
            c.save('reminder', r)
    settings = _settings()
    if settings.get('weekly_checkin', True):
        _upsert(f'aspect:checkin:{wk.isoformat()}', 'Weekly career check-in with your coach', _iso(max(datetime.combine(wk, datetime.min.time()) + timedelta(hours=9), datetime.now().replace(second=0, microsecond=0)), True),
                'coach', 'Open the career coach and ask “What should I focus on this week?”', None, True, keep_due=True)


def _settings():
    try:
        return c.get('assistant_settings', 'settings')
    except HTTPException:
        return dict(id='settings', weekly_checkin=True, notify=True)


def all_reminders(refresh=True):
    if refresh:
        refresh_aspect_reminders()
    rems = [r for r in c.records('reminder') if r.get('due')]
    now = datetime.now()
    for r in rems:
        dt = _d(r['due'])
        r['overdue'] = bool(dt and dt.date() < now.date() and not r['done'])
        r['is_due'] = bool(dt and dt <= now and not r['done'])
        if r.get('snoozed_until') and _d(r['snoozed_until']) and _d(r['snoozed_until']) > now:
            r['is_due'] = False
    rems.sort(key=lambda r: (r['done'], r['due']))
    return rems


@router.get('/reminders')
def list_reminders(include_done: bool = False):
    rems = all_reminders()
    if not include_done:
        rems = [r for r in rems if not r['done']]
    return dict(reminders=rems, due=sum(r['is_due'] for r in rems), settings=_settings())


class NewReminder(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    due: str = Field(min_length=10, max_length=16)
    detail: str = Field('', max_length=1000)
    category: str = 'custom'
    app_id: str | None = None


@router.post('/reminders')
def add_reminder(req: NewReminder):
    if not _d(req.due):
        raise HTTPException(400, 'Use a date like 2026-12-01 or 2026-12-01T14:30')
    if req.app_id:
        c.get('application', req.app_id)
    return c.save('reminder', dict(id=c.ident(), key=None, title=req.title, detail=req.detail, due=req.due,
                                   category=req.category[:30], app_id=req.app_id, auto=False, done=False,
                                   notified=False, created_at=c.now()))


class ReminderEdit(BaseModel):
    done: bool | None = None
    due: str | None = None
    title: str | None = None
    snooze_days: int | None = Field(None, ge=0, le=60)
    snooze_hours: int | None = Field(None, ge=0, le=72)


@router.patch('/reminders/{rid}')
def edit_reminder(rid: str, req: ReminderEdit):
    r = c.get('reminder', rid)
    if req.done is not None:
        r.update(done=req.done, closed_by='user' if req.done else None, done_at=c.now() if req.done else None)
    if req.due:
        if not _d(req.due):
            raise HTTPException(400, 'Invalid date')
        r.update(due=req.due, notified=False, done=False)
    if req.title:
        r['title'] = req.title[:300]
    if req.snooze_days or req.snooze_hours:
        until = datetime.now() + timedelta(days=req.snooze_days or 0, hours=req.snooze_hours or 0)
        r.update(snoozed_until=_iso(until, True), notified=False)
    return c.save('reminder', r)


@router.delete('/reminders/{rid}')
def delete_reminder(rid: str):
    r = c.get('reminder', rid)
    if r.get('auto'):
        # Automatic reminders would come back on the next refresh; dismiss instead.
        r.update(done=True, closed_by='user', done_at=c.now())
        c.save('reminder', r)
        return dict(dismissed=True)
    with c.db() as con:
        con.execute("DELETE FROM records WHERE id=? AND kind='reminder'", (rid,))
    return dict(deleted=True)


class AssistantSettings(BaseModel):
    weekly_checkin: bool = True
    notify: bool = True


@router.put('/reminders/settings')
def save_settings(req: AssistantSettings):
    return c.save('assistant_settings', dict(id='settings', **req.model_dump()))


def _ics_escape(s):
    return re.sub(r'([,;\\])', r'\\\1', str(s or '')).replace('\n', '\\n')


@router.get('/reminders.ics')
def reminders_ics():
    """Subscribe/import in Apple Calendar so reminders fire even when CareerOS is closed."""
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//CareerOS//Reminders//EN', 'X-WR-CALNAME:CareerOS']
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    for r in all_reminders(refresh=True):
        if r['done']:
            continue
        dt = _d(r['due'])
        if not dt:
            continue
        lines += ['BEGIN:VEVENT', f"UID:{r['id']}@careeros.local", f'DTSTAMP:{stamp}']
        if 'T' in r['due']:
            lines += [f"DTSTART:{dt.strftime('%Y%m%dT%H%M%S')}", f"DTEND:{(dt + timedelta(minutes=30)).strftime('%Y%m%dT%H%M%S')}"]
        else:
            lines += [f"DTSTART;VALUE=DATE:{dt.strftime('%Y%m%d')}", f"DTEND;VALUE=DATE:{(dt + timedelta(days=1)).strftime('%Y%m%d')}"]
        lines += [f"SUMMARY:{_ics_escape(r['title'])}", f"DESCRIPTION:{_ics_escape(r.get('detail', ''))}",
                  'BEGIN:VALARM', 'ACTION:DISPLAY', f"DESCRIPTION:{_ics_escape(r['title'])}", 'TRIGGER:-PT0M' if 'T' in r['due'] else 'TRIGGER:PT9H',
                  'END:VALARM', 'END:VEVENT']
    lines.append('END:VCALENDAR')
    return Response('\r\n'.join(lines) + '\r\n', media_type='text/calendar',
                    headers={'Content-Disposition': 'attachment; filename="CareerOS-reminders.ics"'})


# ------------------------------------------------------------------ application details

class AppDetails(BaseModel):
    deadline: str | None = None
    applied_at: str | None = None
    screen_at: str | None = None
    assessment_due: str | None = None
    interview_at: str | None = None
    offer_deadline: str | None = None
    follow_up_at: str | None = None
    next_step: str | None = Field(None, max_length=200)
    next_step_at: str | None = None
    contact: str | None = Field(None, max_length=300)
    url: str | None = Field(None, max_length=2000)
    compensation: str | None = Field(None, max_length=200)
    location: str | None = Field(None, max_length=200)
    priority: Literal['high', 'medium', 'low', ''] | None = None
    notes: str | None = Field(None, max_length=5000)


DATE_FIELDS = ('deadline', 'applied_at', 'screen_at', 'assessment_due', 'interview_at', 'offer_deadline', 'follow_up_at', 'next_step_at')


@router.patch('/applications/{aid}/details')
def app_details(aid: str, req: AppDetails):
    a = c.get('application', aid)
    changed = []
    for k, v in req.model_dump(exclude_none=True).items():
        v = v.strip() if isinstance(v, str) else v
        if k in DATE_FIELDS and v and not _d(v):
            raise HTTPException(400, f'{k.replace("_", " ")}: use a date like 2026-12-01')
        if k == 'url' and v and not v.startswith(('http://', 'https://')):
            raise HTTPException(400, 'Link must start with https://')
        if a.get(k, '') != v:
            a[k] = v
            changed.append(k)
    if changed:
        a['history'].append(dict(action='details', note='Updated ' + ', '.join(x.replace('_', ' ') for x in changed), at=c.now()))
        if 'deadline' in changed:
            try:
                j = c.get('job', a['job_id'])
                j['deadline'] = a['deadline']
                c.save('job', j)
            except HTTPException:
                pass
    a = c.save('application', a)
    sync_app_reminders(a)
    return a


@router.post('/reminders/rebuild')
def rebuild_all():
    for a in c.records('application'):
        sync_app_reminders(a)
    return list_reminders()


# ------------------------------------------------------------------ chat

APP_GUIDE = """CareerOS is a private, local career workspace. Data stays on this computer. It never submits applications.
Pages: CareerOS (/career), Resume Studio a.k.a. ResumeIQ (/) for a one-off resume-vs-job analysis, UniStudio (/uni) for academic CVs.
Profiles: the chip in the top bar switches between local profiles (each has its own data and optional passcode). Personalize (themes, backgrounds, photo, music dock bottom-left) from the profile menu.
CareerOS steps (top bar):
1 Vault — add sources: resume, LinkedIn export (LinkedIn → More → Save to PDF), portfolio, website, GitHub. Upload a file, paste text, or "Import from a link" (the local AI reads public pages and GitHub). Read each source and click "I reviewed this — mark verified"; only verified sources are used.
2 Path — "Add to your profile" new skills, results, roles, certifications, projects (confirm each is true); everything updates automatically. Shows career tracks your vault supports, skill gaps across your jobs, best-aligned jobs, and "AI career ideas" (paths beyond job titles, with evidence, gaps and next steps).
3 Jobs — paste a link (any public posting; the AI pulls title, employer, pay, deadline) or a file, or paste text. "Tailor →" starts a resume.
4 Tailor — pick a job and a verified base resume; CareerOS reorders and selects your real experience for the job, scores it (ResumeIQ standards), and lists gaps. It never adds claims your sources lack.
5 Review — edit sections with live preview; "Suggested improvements" and "AI rewrite suggestions" (apply the true ones). Any edit clears approval. Approve with the three checkboxes, then download PDF/DOCX/TXT. "Add to tracker".
6 Letter — a one-page cover letter from the same facts; add your own reason for applying, check the Harvard checklist, approve, download.
7 Tracker — columns Preparing, Applied, Screening & tests, Interviewing, Offer, Closed. Each card: status (draft, ready, submitted, screening, assessment, interview, final round, offer, accepted, declined, rejected, withdrawn, no response), deadline, applied date, screen/interview/assessment dates, offer reply deadline, follow-up date, next step, contact, notes, history. Marking "submitted" requires confirming you applied yourself and an approved resume.
Reminders (bell icon): automatic reminders for deadlines (3 days before and day-of), follow-ups (7 days after applying), interviews and assessments (day before and day-of), offer replies, plus app reminders (sources to verify, resumes to approve or refresh, untailored jobs, weekly check-in). Add your own, snooze, mark done, or "Add to Calendar" (.ics) so alerts show even when CareerOS is closed. Desktop notifications appear while CareerOS is running.
Assistant (chat bubble, bottom-right): "Help" answers how-to, resume, cover letter, CV and career questions; "Career coach" knows your progress and asks questions. Paste a job link in either to import it, ask to "tailor a resume for <job>" to build and track one, or "remind me to … on <date>".
Rules: never fabricate; only you approve documents; numbers and skills must be true."""

HELP_SYS = """You are the CareerOS help assistant, running locally and privately on the user's computer.
Answer questions about using CareerOS, resumes, cover letters, academic CVs, LinkedIn, job search and careers.
Be concise and practical: short paragraphs or a few bullets, plain language, under 180 words unless asked for more.
When explaining the app, name the exact step and button from the guide. Never invent app features not in the guide.
Never invent facts about the user; if you need a detail, ask. Never claim you did something in the app — actions only happen when the user presses a button.

APP GUIDE:
{guide}

USER'S CURRENT STATE:
{state}

USER'S BASE RESUME (excerpt, for resume/CV insight questions):
{resume}"""

COACH_SYS = """You are an expert career coach inside CareerOS (local, private). Today is {today}.
You know the user's real progress (below). Use it: name specific jobs, dates, gaps and next actions. Prioritize what is due soonest.
Style: warm, direct, specific. Under 200 words. Use short bullets for plans.
Coaching method: diagnose, recommend 1–3 concrete actions, then end with exactly ONE focused question that helps you understand their goals, constraints or experience better (pick from OPEN QUESTIONS when relevant).
Truthfulness: never invent experience, numbers or credentials for the user. If they tell you a new fact (skill, result, role), tell them to add it in Path → "Add to your profile" so every document updates.
You cannot press buttons; say what to click. Interview prep: give likely questions for that role and a STAR outline using only their real experience.

PROGRESS:
{progress}

OPEN QUESTIONS (things CareerOS doesn't know yet):
{questions}

CAREER PATH ANALYSIS:
{path}

BASE RESUME (excerpt):
{resume}"""


def _resume_excerpt(n=3000):
    from . import sync
    try:
        base = sync.effective_base()
    except Exception:
        base = None
    return (base['text'][:n] if base else '(no verified resume yet)')


def _state_text():
    srcs = c.records('source')
    jobs = c.records('job')
    apps = c.records('application')
    drafts = c.records('draft')
    return (f"{len(srcs)} vault sources ({sum(s['verified'] for s in srcs)} verified); {len(jobs)} saved jobs; "
            f"{len(drafts)} resume drafts ({sum(bool(d.get('approved_hash')) for d in drafts)} approved); {len(apps)} tracked applications.")


def _progress():
    apps = c.records('application')
    by = {}
    for a in apps:
        by.setdefault(a['status'], []).append(a)
    lines = [_state_text(), 'Applications by status: ' + ', '.join(f'{k} {len(v)}' for k, v in sorted(by.items()))]
    today = date.today()
    dated = []
    for a in apps:
        if a['status'] in CLOSED:
            continue
        for f in DATE_FIELDS:
            dt = _d(a.get(f))
            if dt and dt.date() >= today - timedelta(days=3):
                dated.append((dt, f"{f.replace('_', ' ')} {a.get(f)}: {a['title']} at {a.get('employer') or '?'} (status {a['status']})"))
    dated.sort()
    if dated:
        lines.append('Upcoming dates:\n' + '\n'.join('- ' + x for _, x in dated[:12]))
    rems = [r for r in all_reminders(refresh=False) if not r['done']][:10]
    if rems:
        lines.append('Open reminders:\n' + '\n'.join(f"- {r['due']}: {r['title']}" for r in rems))
    active = [a for a in apps if a['status'] not in CLOSED and a['status'] not in PRE][:10]
    if active:
        lines.append('In progress:\n' + '\n'.join(f"- {a['title']} at {a.get('employer') or '?'}: {a['status']}"
                                                   + (f", next: {a['next_step']}" if a.get('next_step') else '') for a in active))
    prep = [a for a in apps if a['status'] in PRE][:8]
    if prep:
        lines.append('Not yet applied (sample):\n' + '\n'.join(f"- {a['title']} at {a.get('employer') or '?'}"
                                                              + (f" (due {a['deadline']})" if a.get('deadline') else '') for a in prep))
    return '\n'.join(lines)


def open_questions():
    qs = []
    apps = c.records('application')
    no_dl = [a for a in apps if a['status'] in PRE and not a.get('deadline')]
    if no_dl:
        qs.append(f"{len(no_dl)} applications have no deadline recorded (e.g. {no_dl[0]['title']} at {no_dl[0].get('employer') or '?'}).")
    sub = [a for a in apps if a['status'] == 'submitted' and not a.get('applied_at')]
    if sub:
        qs.append(f"{len(sub)} submitted applications have no applied date.")
    if not any(a['status'] not in PRE for a in apps):
        qs.append("Has the user submitted any applications yet? Which ones matter most?")
    paths = cached_paths().get('paths') or []
    if not paths:
        qs.append("Which kind of work, industry, location/remote preference and salary target does the user want?")
    if not [s for s in c.records('source') if s['verified'] and s['kind'] in ('github', 'portfolio', 'website')]:
        qs.append("Does the user have a portfolio, website or GitHub to add as evidence?")
    try:
        notes = c.get('assistant_settings', 'coach_notes').get('notes', '')
    except HTTPException:
        notes = ''
    if notes:
        qs.append('Known from earlier chats: ' + notes[:600])
    return '\n'.join('- ' + q for q in qs) or '- none'


def _path_text():
    from . import sync
    try:
        p = sync.path_report()
    except Exception:
        return '(not available)'
    out = [p['summary'], 'Top gaps: ' + ', '.join(f"{g['skill']} ({g['jobs']} jobs)" for g in p['gaps'][:6])]
    ai_p = cached_paths().get('paths') or []
    if ai_p:
        out.append('AI career ideas: ' + '; '.join(x['title'] for x in ai_p))
    return '\n'.join(out)


# ---- deterministic actions (buttons the user presses) ----

URL_RE = re.compile(r'(https?://[^\s<>()"\']+|(?:www\.)[^\s<>()"\']+|\b[a-z0-9-]+\.(?:com|io|co|org|net|gov|edu|dev|app)/[^\s<>()"\']*)', re.I)
WEEKDAYS = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']
MONTHS = {m: i + 1 for i, m in enumerate(['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'])}


def parse_when(text: str, today: date | None = None) -> str | None:
    t = text.lower()
    today = today or date.today()
    d = None
    if m := re.search(r'\b(\d{4}-\d{2}-\d{2})\b', t):
        d = _clean_date(m.group(1)) and date.fromisoformat(m.group(1))
    elif 'day after tomorrow' in t:
        d = today + timedelta(days=2)
    elif 'tomorrow' in t:
        d = today + timedelta(days=1)
    elif re.search(r'\btonight\b|\btoday\b|\bthis (afternoon|evening)\b', t):
        d = today
    elif m := re.search(r'\bin (\d+|a|an|one|two|three) (day|week|month)s?\b', t):
        n = {'a': 1, 'an': 1, 'one': 1, 'two': 2, 'three': 3}.get(m.group(1)) or int(m.group(1))
        d = today + timedelta(days=n * {'day': 1, 'week': 7, 'month': 30}[m.group(2)])
    elif 'next week' in t:
        d = _monday(today) + timedelta(days=7)
    elif m := re.search(r'\b(?:on |next |this )?(' + '|'.join(WEEKDAYS) + r')\b', t):
        wd = WEEKDAYS.index(m.group(1))
        d = today + timedelta(days=(wd - today.weekday()) % 7 or 7)
    elif m := re.search(r'\b(' + '|'.join(MONTHS) + r')[a-z]*\.? (\d{1,2})(?:st|nd|rd|th)?\b', t):
        mo, dy = MONTHS[m.group(1)], int(m.group(2))
        try:
            d = date(today.year, mo, dy)
            if d < today:
                d = date(today.year + 1, mo, dy)
        except ValueError:
            d = None
    elif m := re.search(r'\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b', t):
        try:
            y = int(m.group(3)) if m.group(3) else today.year
            d = date(y + 2000 if y < 100 else y, int(m.group(1)), int(m.group(2)))
        except ValueError:
            d = None
    if not d:
        return None
    hm = re.search(r'\b(?:at )?(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b', t)
    if hm:
        h = int(hm.group(1)) % 12 + (12 if hm.group(3) == 'pm' else 0)
        return f'{d.isoformat()}T{h:02d}:{int(hm.group(2) or 0):02d}'
    return d.isoformat()


GENERIC = {'inc', 'llc', 'corp', 'corporation', 'company', 'co', 'the', 'america', 'americas', 'usa', 'group', 'ltd', 'and', 'of'}


def match_jobs(text: str, limit: int = 3) -> list[dict]:
    """Jobs the message most likely refers to: by title wording and/or employer name."""
    from rapidfuzz import fuzz
    words = set(re.findall(r'[a-z0-9.+#]+', text.lower()))
    out = []
    for j in c.records('job'):
        emp = [w for w in re.findall(r'[a-z0-9.+#]+', (j.get('employer') or '').lower()) if w not in GENERIC and len(w) > 1]
        emp_hit = sum(w in words for w in emp) / len(emp) if emp else 0
        title = re.sub(r'\(.*?\)|—.*$|req \d+', '', j['title'].lower()).strip()
        t_score = fuzz.partial_ratio(title, text.lower()) if len(title) > 3 else 0
        score = t_score + 60 * emp_hit
        if t_score >= 85 or emp_hit >= 0.99 or (len(emp) >= 3 and emp_hit >= 0.66) or score >= 110:
            out.append((score, j))
    out.sort(key=lambda x: -x[0])
    return [j for _, j in out[:limit]]


def detect_actions(msg: str) -> list[dict]:
    acts = []
    for raw in URL_RE.findall(msg)[:3]:
        url = raw.rstrip('.,);')
        k = guess_kind(url)
        if k == 'job':
            acts.append(dict(type='import_job', url=url, label='Import this job'))
            acts.append(dict(type='import_tailor', url=url, label='Import, tailor a resume & track it'))
        elif k == 'linkedin':
            acts.append(dict(type='info', label='How to add LinkedIn', message=ai.fetch_source(url)['message']))
        else:
            acts.append(dict(type='import_source', url=url, kind=k, label=f'Add to vault as {k}'))
            acts.append(dict(type='import_job', url=url, label='It’s a job posting — import it'))
    low = msg.lower()
    if re.search(r'\bremind(er)?\b', low):
        when = parse_when(low)
        what = re.sub(r'^.*?\bremind(?:er)?\b\s*(?:me\s*)?(?:to\s*|about\s*|that\s*)?', '', msg, flags=re.I | re.S).strip()
        what = re.sub(r'\b(on|by|at|in|next|this|tomorrow|today|tonight)\b.*$', '', what, flags=re.I).strip(' .,!') or 'Career task'
        if when:
            acts.append(dict(type='reminder', title=what[:1].upper() + what[1:120], due=when, label=f'Set reminder for {when.replace("T", " ")}'))
        else:
            acts.append(dict(type='open', target='reminders', label='Open reminders to pick a date'))
    if not URL_RE.search(msg) and re.search(r'\b(tailor|customi[sz]e|resume for|cv for|track|apply (to|for))\b', low):
        apps = {a['job_id']: a for a in c.records('application')}
        for j in match_jobs(msg):
            name = j['title'][:60] + (' · ' + j['employer'][:40] if j.get('employer') else '')
            if j['id'] in apps:
                acts.append(dict(type='open_draft', draft_id=apps[j['id']]['draft_id'], label=f"Open your tailored resume: {name}"))
            else:
                acts.append(dict(type='tailor', job_id=j['id'], label=f"Tailor a resume & track: {name}"))
    return acts


class ChatMsg(BaseModel):
    mode: Literal['help', 'coach'] = 'help'
    message: str = Field(min_length=1, max_length=8000)
    page: str = ''


def _thread(mode):
    try:
        return c.get('chat', mode)
    except HTTPException:
        return dict(id=mode, messages=[], created_at=c.now())


@router.get('/ai/chat/{mode}')
def get_thread(mode: Literal['help', 'coach']):
    return _thread(mode)


@router.delete('/ai/chat/{mode}')
def clear_thread(mode: Literal['help', 'coach']):
    with c.db() as con:
        con.execute("DELETE FROM records WHERE id=? AND kind='chat'", (mode,))
    return dict(cleared=True)


@router.post('/ai/chat')
def chat(req: ChatMsg):
    from . import accounts
    profile = accounts.CURRENT.get()
    th = _thread(req.mode)
    if req.mode == 'help':
        system = HELP_SYS.format(guide=APP_GUIDE, state=_state_text() + (f"\nThe user is on the '{req.page}' step." if req.page else ''),
                                 resume=_resume_excerpt(2500))
    else:
        system = COACH_SYS.format(today=date.today().strftime('%A %B %d, %Y'), progress=_progress(), questions=open_questions(),
                                  path=_path_text(), resume=_resume_excerpt(3000))
    history = [dict(role=m['role'], content=m['content']) for m in th['messages'][-10:]]
    acts = detect_actions(req.message)
    shown = [a['label'] for a in acts if a['type'] != 'info']
    if shown:
        system += ('\n\nBUTTONS SHOWN UNDER YOUR REPLY: ' + '; '.join(f'[{x}]' for x in shown) +
                   '\nNothing has happened yet: the user must press a button. Point them to the matching button in a few words '
                   '(e.g. "Press **Set reminder** below"). Never say a reminder was set, a job imported or a resume built.')
    else:
        system += ('\n\nNo action buttons are shown this time. If the user asks you to do something in the app, give the exact '
                   'steps (or suggest phrasing like "remind me to … on Friday" / pasting a job link). Never claim you did it.')
    th['messages'].append(dict(role='user', content=req.message, at=c.now()))
    c.save('chat', th)

    def stream():
        # Each chunk may run on a different worker thread, so the active
        # profile is set only around the final save (one synchronous step).
        parts = []
        try:
            yield json.dumps(dict(actions=acts)) + '\n'
            for piece in ai.chat_stream(system, history + [dict(role='user', content=req.message)]):
                parts.append(piece)
                yield json.dumps(dict(t=piece)) + '\n'
        except ai.AIUnavailable as e:
            yield json.dumps(dict(error=str(e))) + '\n'
        finally:
            reply = ''.join(parts).strip()
            if reply:
                tok = accounts.CURRENT.set(profile)
                try:
                    t2 = _thread(req.mode)
                    t2['messages'].append(dict(role='assistant', content=reply, actions=acts, at=c.now()))
                    t2['messages'] = t2['messages'][-60:]
                    c.save('chat', t2)
                    if req.mode == 'coach':
                        _remember(req.message)
                finally:
                    accounts.CURRENT.reset(tok)
        yield json.dumps(dict(done=True)) + '\n'

    return StreamingResponse(stream(), media_type='application/x-ndjson')


def _remember(user_msg: str):
    """Keep a short, verbatim log of what the user told the coach about goals and
    preferences so later sessions don't re-ask. Not used as resume evidence."""
    if not re.search(r'\b(i want|i prefer|my goal|i\'m looking|i am looking|remote|relocat|salary|i like|i don\'t|i do not|interested in|target)\b', user_msg, re.I):
        return
    try:
        rec = c.get('assistant_settings', 'coach_notes')
    except HTTPException:
        rec = dict(id='coach_notes', notes='')
    rec['notes'] = (rec['notes'] + '\n' + f"[{date.today().isoformat()}] {user_msg.strip()[:300]}").strip()[-1500:]
    c.save('assistant_settings', rec)


class Act(BaseModel):
    type: Literal['import_job', 'import_tailor', 'import_source', 'tailor', 'reminder']
    url: str = ''
    kind: str = 'website'
    job_id: str = ''
    title: str = ''
    due: str = ''


def tailor_and_track(job_id: str) -> dict:
    from . import sync
    base = sync.effective_base()
    if not base:
        raise HTTPException(409, 'Verify a resume in the vault first')
    draft = c.build(job_id, c.Build(resume_source_id=base['id'], evidence_source_ids=sync.evidence_ids(base['id'])))
    app = c.track(c.Track(draft_id=draft['id']))
    return dict(draft=draft, application=app)


@router.post('/ai/act')
def act(req: Act):
    if req.type == 'reminder':
        r = add_reminder(NewReminder(title=req.title or 'Career task', due=req.due))
        return dict(message=f"Reminder set for {req.due.replace('T', ' ')}.", reminder=r)
    if req.type == 'import_source':
        out = import_link(Link(url=req.url, kind=req.kind if req.kind in ('portfolio', 'website', 'github', 'resume') else 'website'))
        return out
    if req.type in ('import_job', 'import_tailor'):
        out = import_link(Link(url=req.url, kind='job'))
        if out['type'] != 'job' or req.type == 'import_job':
            return out
        res = tailor_and_track(out['job']['id'])
        return dict(type='tailored', job=out['job'], **res,
                    message='Job imported, tailored resume built and added to your tracker. Review and approve it before applying.')
    if req.type == 'tailor':
        res = tailor_and_track(req.job_id)
        return dict(type='tailored', **res, message='Tailored resume built and added to your tracker. Review and approve it before applying.')
    raise HTTPException(400, 'Unknown action')


# ------------------------------------------------------------------ desktop notifications

_NOTIFIER = {'started': False}


def _notify(title: str, body: str):
    if sys.platform != 'darwin':
        return
    q = lambda s: s.replace('\\', '\\\\').replace('"', '\\"')[:200]
    try:
        subprocess.run(['osascript', '-e', f'display notification "{q(body)}" with title "CareerOS" subtitle "{q(title)}" sound name "Glass"'],
                       timeout=10, capture_output=True)
    except Exception:
        pass


def _check_all_profiles():
    from . import accounts
    for p in accounts.load():
        tok = accounts.CURRENT.set(p)
        try:
            if not _settings().get('notify', True):
                continue
            now = datetime.now()
            for r in c.records('reminder'):
                if r['done'] or r.get('notified'):
                    continue
                dt = _d(r['due'])
                snooze = _d(r.get('snoozed_until') or '')
                if dt and dt <= now and (not snooze or snooze <= now):
                    if p.get('passcode_hash'):  # locked profile: don't show details on screen
                        _notify(f"Reminder for {p.get('name', 'your profile')}", 'Open CareerOS to see it.')
                    else:
                        _notify(r['title'], r.get('detail') or 'Open CareerOS to see it.')
                    r['notified'] = True
                    c.save('reminder', r)
        except Exception:
            pass
        finally:
            accounts.CURRENT.reset(tok)


def start_notifier():
    if _NOTIFIER['started'] or os.environ.get('CAREEROS_DB') or os.environ.get('CAREEROS_NO_NOTIFY') or 'pytest' in sys.modules:
        return
    _NOTIFIER['started'] = True

    def loop():
        time.sleep(20)
        while True:
            _check_all_profiles()
            time.sleep(120)

    threading.Thread(target=loop, daemon=True, name='careeros-reminders').start()
