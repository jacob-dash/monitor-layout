"""Nova's microphone, switched from outside her page (rust/src/lib.rs has the same as pepsi::nova).

Her server runs in the background session, where a key pressed on the desktop (F24) no longer reaches her. Her page
lives in the Market Wall's window, and the wall passes the switch on to it.
"""
import json
import os
import urllib.request
from pathlib import Path

from deskkit import registry

TOKEN_FILE = Path(os.environ.get('LOCALAPPDATA', '')) / 'waifu' / 'nova-local.token'  # rewritten at each start of hers


def listening(timeout=2):
    """Whether she listens on any of her pages; None with no page up, no speech recognition or no answer."""
    try:
        request = urllib.request.Request(f"http://127.0.0.1:{registry.PORTS['nova']}/api/mic",
                                         headers={'X-Nova-Token': TOKEN_FILE.read_text(encoding='utf-8-sig').strip()})
        with urllib.request.urlopen(request, timeout=timeout) as reply:
            state = json.load(reply)
    except (OSError, ValueError):
        return None
    return bool(state.get('listening')) if state.get('stt') and state.get('pages') else None


def news(change=None):
    """The wall's last word on her microphone (on, change), as soon as there is one past this count. Waits up to
    20 s; the same count again means nothing was said. Raises OSError or ValueError without a wall."""
    after = '' if change is None else change
    with urllib.request.urlopen(f"http://127.0.0.1:{registry.PORTS['market_wall']}/api/mic?after={after}", timeout=25) as reply:
        told = json.load(reply)
    return told['on'], told['change']


def listen(on):
    """Switch her microphone; whether the wall took it."""
    body = json.dumps(dict(do='mic', on=bool(on))).encode()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{registry.PORTS['market_wall']}/api/action", body, timeout=4) as reply:
            return reply.status == 200
    except OSError:
        return False
