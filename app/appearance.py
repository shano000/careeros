"""Personalization: appearance preferences, background image, profile photo,
and music (embedded players + control of the Spotify / Apple Music desktop apps).

Everything is stored per profile on this machine. Uploaded images are decoded
and re-encoded with Pillow (strips metadata such as GPS location and anything
that isn't image data). Music control runs fixed AppleScript commands against
apps that are already running; nothing user-typed is ever put into a script.
"""
from __future__ import annotations

import html
import io
import json
import platform
import re
import shutil
import subprocess
import time
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from PIL import Image, ImageOps
from pydantic import BaseModel

from . import accounts

router = APIRouter()
MAX_IMAGE = 15 * 1024 * 1024

DEFAULTS = dict(
    mode='system',            # system | light | dark
    scene='paper',            # surface tint family
    accent='#2b54d6',
    corners='soft',           # sharp | soft | round
    headings='serif',         # serif | sans | rounded
    width='comfortable',      # comfortable | wide | full
    density='cozy',           # cozy | compact
    bg=dict(kind='none', preset='aurora', dim=35, blur=0, glass=82),
    layout={},                # page -> group -> [[keys per column]]
    music=dict(links=[], dock='closed', last=None),
)


def _profile_id() -> str:
    p = accounts.CURRENT.get()
    return p['id'] if p else 'default'


def media_dir(pid: str | None = None) -> Path:
    d = accounts.home() / 'media' / (pid or _profile_id())
    d.mkdir(parents=True, exist_ok=True)
    return d


def _merge(base: dict, new: dict) -> dict:
    out = dict(base)
    for k, v in new.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict) and k != 'layout':
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def _load() -> dict:
    from . import career
    try:
        rec = career.get('appearance', 'prefs')
    except HTTPException:
        rec = dict(id='prefs', prefs={})
    return rec


@router.get('/api/appearance')
def get_appearance():
    rec = _load()
    prefs = _merge(DEFAULTS, rec.get('prefs', {}))
    bg = media_dir() / 'background.jpg'
    return dict(prefs=prefs, background=(f'/api/appearance/background?v={int(bg.stat().st_mtime)}' if bg.exists() else None))


class Prefs(BaseModel):
    prefs: dict


@router.put('/api/appearance')
def put_appearance(req: Prefs):
    from . import career
    rec = _load()
    prefs = _merge(rec.get('prefs', {}), req.prefs)
    prefs = {k: v for k, v in prefs.items() if k in DEFAULTS}
    if 'accent' in prefs and not re.fullmatch(r'#[0-9a-fA-F]{6}', str(prefs['accent'])):
        raise HTTPException(400, 'Accent must be a color like #2b54d6')
    if len(json.dumps(prefs)) > 200_000:
        raise HTTPException(413, 'Preferences are too large')
    career.save('appearance', dict(id='prefs', prefs=prefs, updated_at=time.time()))
    return get_appearance()


def _read_image(data: bytes) -> Image.Image:
    if len(data) > MAX_IMAGE:
        raise HTTPException(413, 'Use an image under 15 MB')
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
    except Exception:
        raise HTTPException(400, 'That file isn’t an image we can read. Try a JPG, PNG, WebP or HEIC exported as JPG.')
    im = ImageOps.exif_transpose(im)
    if im.mode not in ('RGB', 'L'):
        bgc = Image.new('RGB', im.size, (24, 24, 28))
        bgc.paste(im.convert('RGBA'), mask=im.convert('RGBA').split()[-1])
        im = bgc
    return im.convert('RGB')


@router.post('/api/appearance/background')
async def upload_background(file: UploadFile = File(...)):
    im = _read_image(await file.read())
    im.thumbnail((2880, 2880))
    out = media_dir() / 'background.jpg'
    im.save(out, 'JPEG', quality=86, optimize=True, progressive=True)
    return get_appearance()


@router.get('/api/appearance/background')
def get_background():
    f = media_dir() / 'background.jpg'
    if not f.exists():
        raise HTTPException(404, 'No background image')
    return FileResponse(f, media_type='image/jpeg', headers={'Cache-Control': 'private, max-age=31536000'})


@router.delete('/api/appearance/background')
def delete_background():
    f = media_dir() / 'background.jpg'
    if f.exists():
        f.unlink()
    return get_appearance()


# ------------------------------------------------------------------ profile photo

@router.post('/api/accounts/avatar')
async def upload_avatar(request: Request, file: UploadFile = File(...)):
    p = accounts.resolve(request)
    if not p:
        raise HTTPException(401, 'profile_required')
    im = ImageOps.fit(_read_image(await file.read()), (320, 320), Image.LANCZOS, centering=(0.5, 0.4))
    im.save(media_dir(p['id']) / 'avatar.jpg', 'JPEG', quality=88)
    reg = accounts.load()
    for x in reg:
        if x['id'] == p['id']:
            x['avatar'] = int(time.time())
    accounts.save_registry(reg)
    return accounts.public(accounts.find(p['id']), p)


@router.delete('/api/accounts/avatar')
def delete_avatar(request: Request):
    p = accounts.resolve(request)
    if not p:
        raise HTTPException(401, 'profile_required')
    f = media_dir(p['id']) / 'avatar.jpg'
    if f.exists():
        f.unlink()
    reg = accounts.load()
    for x in reg:
        if x['id'] == p['id']:
            x.pop('avatar', None)
    accounts.save_registry(reg)
    return accounts.public(accounts.find(p['id']), p)


@router.get('/api/accounts/{pid}/avatar')
def get_avatar(pid: str):
    if not re.fullmatch(r'[a-z0-9]{1,40}', pid):
        raise HTTPException(404, 'not found')
    f = accounts.home() / 'media' / pid / 'avatar.jpg'
    if not f.exists():
        raise HTTPException(404, 'No photo')
    return FileResponse(f, media_type='image/jpeg', headers={'Cache-Control': 'private, max-age=31536000'})


# ------------------------------------------------------------------ music: embeds

def embed_for(link: str) -> dict:
    """Turn a share link into an official embed URL. Only these providers."""
    link = (link or '').strip()
    u = urlparse(link if '://' in link else 'https://' + link)
    host = (u.hostname or '').lower()
    path = u.path
    if host in ('open.spotify.com', 'spotify.link') or link.startswith('spotify:'):
        if link.startswith('spotify:'):
            parts = link.split(':')
            kind, sid = (parts[1], parts[2]) if len(parts) >= 3 else ('', '')
        else:
            m = re.search(r'/(playlist|album|track|artist|episode|show)/([A-Za-z0-9]{10,40})', path)
            kind, sid = (m.group(1), m.group(2)) if m else ('', '')
        if kind in ('playlist', 'album', 'track', 'artist', 'episode', 'show') and re.fullmatch(r'[A-Za-z0-9]{10,40}', sid):
            return dict(provider='Spotify', kind=kind, embed=f'https://open.spotify.com/embed/{kind}/{sid}?utm_source=generator&theme=0', height=352)
    if host in ('music.apple.com', 'embed.music.apple.com'):
        if re.fullmatch(r'/[a-z]{2}/(album|playlist|station|song|music-video)/[^?#]+', path):
            q = ('?i=' + parse_qs(u.query)['i'][0]) if 'i' in parse_qs(u.query) and parse_qs(u.query)['i'][0].isdigit() else ''
            kind = path.split('/')[2]
            return dict(provider='Apple Music', kind=kind, embed=f'https://embed.music.apple.com{quote(path)}{q}', height=450)
    if host in ('youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com', 'youtu.be'):
        q = parse_qs(u.query)
        lid = q.get('list', [''])[0]
        vid = path.strip('/') if host == 'youtu.be' else q.get('v', [''])[0]
        if lid and re.fullmatch(r'[A-Za-z0-9_-]{10,64}', lid):
            return dict(provider='YouTube', kind='playlist', embed=f'https://www.youtube-nocookie.com/embed/videoseries?list={lid}', height=260)
        if vid and re.fullmatch(r'[A-Za-z0-9_-]{6,20}', vid):
            return dict(provider='YouTube', kind='video', embed=f'https://www.youtube-nocookie.com/embed/{vid}', height=260)
    if host in ('soundcloud.com', 'www.soundcloud.com', 'on.soundcloud.com'):
        if re.fullmatch(r'/[A-Za-z0-9_-]+(/[A-Za-z0-9_-]+){0,2}/?', path) and host != 'on.soundcloud.com':
            clean = f'https://soundcloud.com{path.rstrip("/")}'
            return dict(provider='SoundCloud', kind='sets' if '/sets/' in path else 'track', embed=f'https://w.soundcloud.com/player/?url={quote(clean, safe="")}&color=%23ff5500&visual=true', height=360)
    raise HTTPException(400, 'Paste a share link from Spotify, Apple Music, YouTube / YouTube Music or SoundCloud (Share → Copy link).')


class Link(BaseModel):
    link: str


@router.post('/api/music/embed')
def music_embed(req: Link):
    return embed_for(req.link)


@router.get('/player', response_class=HTMLResponse)
def player(link: str = '', title: str = ''):
    """Mini player window. Keeps playing while you move between pages."""
    e = embed_for(link) if link else None
    frame = (f'<iframe src="{html.escape(e["embed"])}" allow="autoplay; clipboard-write; encrypted-media; fullscreen; picture-in-picture" '
             f'loading="eager" referrerpolicy="strict-origin-when-cross-origin"></iframe>') if e else ''
    name = html.escape(title or (f'{e["provider"]} {e["kind"]}' if e else 'Focus sounds'))
    return (Path(__file__).resolve().parent.parent / 'static' / 'player.html').read_text().replace('{{FRAME}}', frame).replace('{{TITLE}}', name).replace('{{HAS}}', '1' if e else '')


# ------------------------------------------------------------------ music: desktop apps (macOS)

APPS = {
    'spotify': dict(name='Spotify', proc='Spotify', paths=['/Applications/Spotify.app', '~/Applications/Spotify.app'], art=True),
    'music': dict(name='Music', proc='Music', paths=['/System/Applications/Music.app', '/Applications/Music.app'], art=False),
}
ACTIONS = {'playpause': 'playpause', 'next': 'next track', 'previous': 'previous track'}


def _osa(script: str) -> tuple[int, str]:
    try:
        r = subprocess.run(['osascript', '-e', script], capture_output=True, text=True, timeout=5)
        return r.returncode, (r.stdout or r.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)


def _installed(a: dict) -> bool:
    return any(Path(p).expanduser().exists() for p in a['paths'])


def _running(a: dict) -> bool:
    try:
        return subprocess.run(['pgrep', '-xq', a['proc']], timeout=3).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def app_status(key: str) -> dict:
    a = APPS[key]
    st = dict(id=key, name=a['name'], installed=_installed(a), running=False, state='stopped')
    if platform.system() != 'Darwin' or not st['installed']:
        return st
    st['running'] = _running(a)
    if not st['running']:
        return st
    art = ' & linefeed & (artwork url of current track)' if a['art'] else ''
    code, out = _osa(f'''tell application "{a['name']}"
  set s to (player state as string)
  if s is "stopped" then return s
  return s & linefeed & (name of current track) & linefeed & (artist of current track) & linefeed & (album of current track){art}
end tell''')
    if code != 0:
        st['state'] = 'needs_permission' if ('-1743' in out or 'Not authorized' in out) else 'unknown'
        st['error'] = out[:200]
        return st
    parts = out.split('\n')
    st['state'] = parts[0]
    if len(parts) >= 4:
        st.update(track=parts[1], artist=parts[2], album=parts[3])
    if len(parts) >= 5 and parts[4].startswith('https://i.scdn.co/'):
        st['artwork'] = parts[4]
    return st


@router.get('/api/music/apps')
def music_apps():
    return [app_status(k) for k in APPS]


@router.post('/api/music/apps/{key}/{action}')
def music_control(key: str, action: str):
    if key not in APPS:
        raise HTTPException(404, 'Unknown app')
    a = APPS[key]
    if platform.system() != 'Darwin' or not _installed(a):
        raise HTTPException(409, f"{a['name']} isn't installed on this Mac")
    if action == 'open':
        subprocess.run(['open', '-a', a['name']], timeout=10)
        time.sleep(1.2)
        return app_status(key)
    if action not in ACTIONS:
        raise HTTPException(400, 'Unknown action')
    if not _running(a):
        raise HTTPException(409, f"Open {a['name']} first")
    code, out = _osa(f'tell application "{a["name"]}" to {ACTIONS[action]}')
    if code != 0:
        if '-1743' in out or 'Not authorized' in out:
            raise HTTPException(403, f"Allow CareerOS to control {a['name']}: System Settings → Privacy & Security → Automation.")
        raise HTTPException(502, f"{a['name']} didn't respond")
    time.sleep(0.25)
    return app_status(key)
