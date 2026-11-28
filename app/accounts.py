"""Local profiles: separate workspaces for different people or roles.

Each profile has its own database (vault, jobs, drafts, letters, CVs,
tracker, progress) and its own output folder. Profiles live on this machine
only. An optional passcode keeps other people who share the computer out of a
profile; it is a privacy lock, not encryption of the files on disk.

The active profile comes from a signed, HttpOnly cookie and is applied to the
request through a context variable that `career.db()` reads.
"""
from __future__ import annotations

import contextvars
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import sqlite3
import time
import uuid
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

router = APIRouter(prefix='/api/accounts')
COOKIE = 'careeros_profile'
CURRENT: contextvars.ContextVar[dict | None] = contextvars.ContextVar('careeros_profile', default=None)
COLORS = ['#2b54d6', '#0f8a5f', '#b4561f', '#8a3fd1', '#c2185b', '#00838f', '#6d4c41', '#455a64']


def home() -> Path:
    p = Path(os.environ.get('CAREEROS_HOME', str(Path(__file__).resolve().parent.parent / 'profile')))
    p.mkdir(parents=True, exist_ok=True)
    return p


def _registry_path() -> Path:
    return home() / 'accounts.json'


def _secret() -> bytes:
    f = home() / '.session_secret'
    if not f.exists():
        f.write_text(secrets.token_hex(32))
        try:
            os.chmod(f, 0o600)
        except OSError:
            pass
    return f.read_text().strip().encode()


def _default_name() -> str:
    db = home() / 'careeros.sqlite3'
    if db.exists():
        try:
            con = sqlite3.connect(db)
            rows = con.execute("SELECT body FROM records WHERE kind='source'").fetchall()
            con.close()
            srcs = sorted((json.loads(b) for (b,) in rows), key=lambda s: (s.get('kind') != 'resume', -len(s.get('text', ''))))
            for s in srcs:
                if s.get('verified') and s.get('kind') in ('resume', 'linkedin') and len(s.get('text', '')) > 200:
                    first = next((l.strip() for l in s['text'].splitlines() if l.strip()), '')
                    if 1 < len(first.split()) <= 5 and re.fullmatch(r"[A-Za-z .,'’-]+", first):
                        return first
        except sqlite3.Error:
            pass
    return 'My profile'


def load() -> list[dict]:
    f = _registry_path()
    if not f.exists():
        reg = [dict(id='default', name=_default_name(), role='', color=COLORS[0], db='careeros.sqlite3', created_at=time.time(), last_used=time.time())]
        save_registry(reg)
        return reg
    return json.loads(f.read_text())


def save_registry(reg: list[dict]):
    f = _registry_path()
    tmp = f.with_suffix('.tmp')
    tmp.write_text(json.dumps(reg, indent=2))
    tmp.replace(f)


def find(pid: str) -> dict | None:
    return next((p for p in load() if p['id'] == pid), None)


def db_path(p: dict) -> Path:
    path = home() / p['db']
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def output_root() -> Path:
    if os.environ.get('CAREEROS_OUTPUT'):
        return Path(os.environ['CAREEROS_OUTPUT'])
    base = Path(__file__).resolve().parent.parent / 'output'
    p = CURRENT.get()
    if p and p['id'] != 'default':
        return base / re.sub(r'[^A-Za-z0-9]+', '_', p['name']).strip('_')
    return base


def current_db() -> Path | None:
    p = CURRENT.get()
    return db_path(p) if p else None


# ------------------------------------------------------------------ passcodes & tokens

def _hash(code: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac('sha256', code.encode(), bytes.fromhex(salt), 200_000).hex()


def _token(p: dict) -> str:
    sig = hmac.new(_secret(), f"{p['id']}:{p.get('passcode_hash', '')}".encode(), 'sha256').hexdigest()[:40]
    return f"{p['id']}.{sig}"


def resolve(request: Request) -> dict | None:
    reg = load()
    tok = request.cookies.get(COOKIE, '')
    if '.' in tok:
        pid = tok.split('.', 1)[0]
        p = next((x for x in reg if x['id'] == pid), None)
        if p and hmac.compare_digest(tok, _token(p)):
            return p
    if len(reg) == 1 and not reg[0].get('passcode_hash'):
        return reg[0]
    return None


def public(p: dict, active: dict | None = None) -> dict:
    return dict(id=p['id'], name=p['name'], role=p.get('role', ''), color=p.get('color', COLORS[0]),
                locked=bool(p.get('passcode_hash')), avatar=p.get('avatar'), tagline=p.get('tagline', ''), last_used=p.get('last_used'), created_at=p.get('created_at'),
                active=bool(active and active['id'] == p['id']))


def _set_cookie(resp: Response, p: dict):
    resp.set_cookie(COOKIE, _token(p), httponly=True, samesite='strict', max_age=60 * 60 * 24 * 180, path='/')


# ------------------------------------------------------------------ API

@router.get('')
def list_profiles(request: Request):
    active = resolve(request)
    return dict(profiles=[public(p, active) for p in sorted(load(), key=lambda p: -(p.get('last_used') or 0))],
                active=public(active, active) if active else None)


class NewProfile(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    role: str = Field('', max_length=80)
    passcode: str = Field('', max_length=128)
    copy_vault: bool = False


@router.post('')
def create_profile(req: NewProfile, request: Request, response: Response):
    if req.passcode and len(req.passcode) < 4:
        raise HTTPException(400, 'Use at least 4 characters for a passcode, or leave it blank')
    reg = load()
    pid = uuid.uuid4().hex[:12]
    p = dict(id=pid, name=req.name.strip(), role=req.role.strip(), color=COLORS[len(reg) % len(COLORS)],
             db=f'accounts/{pid}/careeros.sqlite3', created_at=time.time(), last_used=time.time())
    if req.passcode:
        p['salt'] = secrets.token_hex(16)
        p['passcode_hash'] = _hash(req.passcode, p['salt'])
    copied = 0
    if req.copy_vault:
        src = resolve(request)
        if not src:
            raise HTTPException(401, 'Open the profile you want to copy from first')
        copied = _copy_vault(db_path(src), db_path(p))
    reg.append(p)
    save_registry(reg)
    _set_cookie(response, p)
    return dict(profile=public(p, p), copied=copied)


def _copy_vault(src: Path, dst: Path) -> int:
    """Copy verified sources and confirmed profile updates (not jobs or drafts)."""
    if not src.exists():
        return 0
    s = sqlite3.connect(src)
    rows = s.execute("SELECT id, kind, body FROM records WHERE kind IN ('source','update')").fetchall()
    s.close()
    d = sqlite3.connect(dst)
    d.execute('CREATE TABLE IF NOT EXISTS records (id TEXT PRIMARY KEY, kind TEXT NOT NULL, body TEXT NOT NULL)')
    n = 0
    for rid, kind, body in rows:
        b = json.loads(body)
        if kind == 'source' and (b.get('derived') or not b.get('verified')):
            continue
        d.execute('INSERT OR REPLACE INTO records VALUES (?,?,?)', (rid, kind, body))
        n += 1
    d.commit()
    d.close()
    return n


class Open(BaseModel):
    passcode: str = ''


_FAILS: dict[str, list[float]] = {}


@router.post('/{pid}/open')
def open_profile(pid: str, req: Open, response: Response):
    reg = load()
    p = next((x for x in reg if x['id'] == pid), None)
    if not p:
        raise HTTPException(404, 'Profile not found')
    if p.get('passcode_hash'):
        recent = [t for t in _FAILS.get(pid, []) if time.time() - t < 300]
        if len(recent) >= 5:
            raise HTTPException(429, 'Too many tries. Wait a few minutes and try again.')
        if not hmac.compare_digest(_hash(req.passcode, p['salt']), p['passcode_hash']):
            _FAILS[pid] = recent + [time.time()]
            raise HTTPException(403, 'That passcode is not right')
        _FAILS.pop(pid, None)
    p['last_used'] = time.time()
    save_registry(reg)
    _set_cookie(response, p)
    return public(p, p)


@router.post('/signout')
def sign_out(response: Response):
    response.delete_cookie(COOKIE, path='/')
    return dict(ok=True)


class EditProfile(BaseModel):
    name: str | None = None
    role: str | None = None
    tagline: str | None = None
    color: str | None = None
    current_passcode: str = ''
    new_passcode: str | None = None     # "" removes the passcode


@router.patch('/{pid}')
def edit_profile(pid: str, req: EditProfile, request: Request, response: Response):
    active = resolve(request)
    if not active or active['id'] != pid:
        raise HTTPException(403, 'Open this profile to change it')
    reg = load()
    p = next(x for x in reg if x['id'] == pid)
    if req.name is not None and req.name.strip():
        p['name'] = req.name.strip()[:80]
    if req.role is not None:
        p['role'] = req.role.strip()[:80]
    if req.tagline is not None:
        p['tagline'] = req.tagline.strip()[:120]
    if req.color is not None:
        if not re.fullmatch(r'#[0-9a-fA-F]{6}', req.color):
            raise HTTPException(400, 'Pick a color from the list')
        p['color'] = req.color
    if req.new_passcode is not None:
        if p.get('passcode_hash') and not hmac.compare_digest(_hash(req.current_passcode, p['salt']), p['passcode_hash']):
            raise HTTPException(403, 'Current passcode is not right')
        if req.new_passcode:
            if len(req.new_passcode) < 4:
                raise HTTPException(400, 'Use at least 4 characters')
            p['salt'] = secrets.token_hex(16)
            p['passcode_hash'] = _hash(req.new_passcode, p['salt'])
        else:
            p.pop('passcode_hash', None)
            p.pop('salt', None)
    save_registry(reg)
    _set_cookie(response, p)
    return public(p, p)


class Remove(BaseModel):
    confirm_name: str
    passcode: str = ''


@router.post('/{pid}/delete')
def delete_profile(pid: str, req: Remove, request: Request, response: Response):
    """Moves the profile's data to profile/accounts/.removed/ (recoverable)."""
    reg = load()
    p = next((x for x in reg if x['id'] == pid), None)
    if not p:
        raise HTTPException(404, 'Profile not found')
    if len(reg) == 1:
        raise HTTPException(409, 'You need at least one profile')
    if req.confirm_name.strip() != p['name']:
        raise HTTPException(409, 'Type the profile name exactly to confirm')
    if p.get('passcode_hash') and not hmac.compare_digest(_hash(req.passcode, p['salt']), p['passcode_hash']):
        raise HTTPException(403, 'That passcode is not right')
    src = db_path(p)
    dest = home() / 'accounts' / '.removed' / f"{p['id']}-{int(time.time())}"
    dest.mkdir(parents=True, exist_ok=True)
    if src.exists():
        shutil.move(str(src), str(dest / src.name))
    (dest / 'profile.json').write_text(json.dumps(p, indent=2))
    save_registry([x for x in reg if x['id'] != pid])
    active = resolve(request)
    if active and active['id'] == pid:
        response.delete_cookie(COOKIE, path='/')
    return dict(ok=True, kept_at=str(dest))


# ------------------------------------------------------------------ saved state

class State(BaseModel):
    data: dict


def _state_get():
    from . import career
    try:
        return career.get('state', 'ui')
    except HTTPException:
        return dict(id='ui', data={}, updated_at=None)


@router.get('/state')
def get_state():
    return _state_get()


@router.put('/state')
def put_state(req: State):
    from . import career
    s = _state_get()
    merged = {**s.get('data', {}), **req.data}
    for k in [k for k, v in merged.items() if v is None]:
        merged.pop(k)
    raw = json.dumps(merged)
    if len(raw) > 2_000_000:
        raise HTTPException(413, 'Saved state is too large')
    prev = s.get('updated_at')
    return career.save('state', dict(id='ui', data=merged, updated_at=time.time(), previous_visit=s.get('previous_visit') if prev and time.time() - prev < 1800 else prev))
