"""The black-out covers (MessengerDock/MonitorPrivacy.exe), as other helpers need to know about them.

The privacy helper writes one line per key to MonitorPrivacy.status on every key press:

    Hide wall (Market Wall): covered
    Hide all (every monitor): visible

A helper whose window a cover hides reads that file to step aside or stop working underneath.
"""
from pathlib import Path

from . import app, registry

STATUS = Path(__file__).resolve().parent.parent / 'MessengerDock' / 'MonitorPrivacy.status'


def cover_on(zone, status=STATUS):
    """Whether a black-out cover is over the named zone ("Market Wall", "Stream Wall", "Messenger Dock"), its
    own or the one for every monitor. None when the file cannot be read this instant or is half written (ask
    again in a moment). A privacy helper that is not running covers nothing, whatever its file still says."""
    try:
        text = status.read_text(encoding='utf-8', errors='replace')
    except FileNotFoundError:
        return False
    except OSError:
        return None
    if f'({zone})' not in text or '(every monitor)' not in text:
        return None
    on = any(line.endswith(': covered') and (f'({zone})' in line or '(every monitor)' in line) for line in text.splitlines())
    return on and app.running(registry.MUTEX['privacy'])
