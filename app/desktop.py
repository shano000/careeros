"""CareerOS desktop app: runs the local server and shows it in a native window.

Run:  .venv/bin/python -m app.desktop      (CareerOS.app does this for you)
Closing the main window stops the server it started. Data stays in ./profile.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)
PORTS = (8000, 8765, 8766)


def _ours(port: int) -> bool | None:
    """True = CareerOS already running there, False = port free, None = something else."""
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{port}/api/accounts', timeout=1.5) as r:
            return 'profiles' in json.loads(r.read())
    except urllib.error.HTTPError:
        return None
    except (urllib.error.URLError, OSError, ValueError):
        import socket
        with socket.socket() as s:
            return False if s.connect_ex(('127.0.0.1', port)) != 0 else None


def start_server():
    for port in PORTS:
        state = _ours(port)
        if state is True:
            return port, None
        if state is False:
            import uvicorn
            server = uvicorn.Server(uvicorn.Config('app.main:app', host='127.0.0.1', port=port, log_level='warning'))
            threading.Thread(target=server.run, daemon=True).start()
            for _ in range(100):
                if _ours(port):
                    return port, server
                time.sleep(0.1)
            raise SystemExit('CareerOS server did not start')
    raise SystemExit('Ports 8000, 8765 and 8766 are in use by other programs')


class Bridge:
    """Functions the pages can call through window.pywebview.api."""

    def __init__(self, port: int):
        self.port = port
        self.player = None

    def open_player(self, link: str = '', title: str = ''):
        import webview
        from . import appearance
        if link:
            try:
                appearance.embed_for(link)
            except Exception:
                return {'ok': False}
        url = f'http://127.0.0.1:{self.port}/player?' + urllib.parse.urlencode({'link': link, 'title': title})
        if self.player is not None:
            try:
                self.player.load_url(url)
                self.player.show()
                return {'ok': True}
            except Exception:
                self.player = None
        self.player = webview.create_window('CareerOS Music', url, width=420, height=600, min_size=(340, 360),
                                            background_color='#0f1116', on_top=False)
        self.player.events.closed += lambda: setattr(self, 'player', None)
        return {'ok': True}


def _brand_process():
    """Show 'CareerOS' and the app icon in the Dock and menu bar."""
    try:
        from Foundation import NSBundle
        from AppKit import NSApplication, NSImage
        info = NSBundle.mainBundle().infoDictionary()
        info['CFBundleName'] = 'CareerOS'
        icon = ROOT / 'packaging' / 'CareerOS.icns'
        if icon.exists():
            NSApplication.sharedApplication().setApplicationIconImage_(NSImage.alloc().initWithContentsOfFile_(str(icon)))
    except Exception:
        pass


def main():
    import webview
    port, server = start_server()
    _brand_process()
    webview.settings['ALLOW_DOWNLOADS'] = True
    webview.settings['OPEN_EXTERNAL_LINKS_IN_BROWSER'] = True
    start = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].startswith('/') else '/career'
    bridge = Bridge(port)
    win = webview.create_window('CareerOS', f'http://127.0.0.1:{port}{start}', js_api=bridge,
                                width=1440, height=920, min_size=(980, 640), background_color='#121317',
                                text_select=True)

    def closed():
        if bridge.player is not None:
            try:
                bridge.player.destroy()
            except Exception:
                pass
    win.events.closed += closed
    store = Path.home() / 'Library' / 'Application Support' / 'CareerOS' / 'webview'
    store.mkdir(parents=True, exist_ok=True)
    webview.start(private_mode=False, storage_path=str(store))
    if server is not None:
        server.should_exit = True


if __name__ == '__main__':
    main()
