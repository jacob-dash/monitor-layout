"""Claude plan limits (the weekly all-models limit and any per-model weekly limit, such as Fable) as Claude
Code's /usage screen shows them. Reads the OAuth token Claude Code keeps in ~/.claude/.credentials.json
(or $CLAUDE_CONFIG_DIR) and only reads it: the token is never refreshed or written back, so when it lapses
the strip says so until Claude Code next runs and renews it."""
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

URL = 'https://api.anthropic.com/api/oauth/usage'


class UsageError(Exception):
    """Why there are no figures, in words short enough for the strip. retry is the seconds to wait."""
    def __init__(self, message, retry=60):
        super().__init__(message)
        self.retry = retry


def credentials_path():
    base = os.environ.get('CLAUDE_CONFIG_DIR') or Path.home() / '.claude'
    return Path(base) / '.credentials.json'


def read_token(path=None):
    try:
        oauth = json.loads(Path(path or credentials_path()).read_text())['claudeAiOauth']
        token = oauth['accessToken']
    except (OSError, ValueError, KeyError, TypeError):
        raise UsageError('Sign in to Claude Code', retry=300)
    expires = oauth.get('expiresAt')
    if isinstance(expires, (int, float)) and expires / 1000 < time.time():
        raise UsageError('Open Claude Code to renew login', retry=120)
    return token


def limits(data):
    """The usage response as [{'label', 'name', 'percent', 'severity', 'resets'}], weekly all-models first."""
    found = []
    for entry in data.get('limits') or []:
        if not isinstance(entry, dict):
            continue
        kind = entry.get('kind')
        if kind == 'weekly_all':
            label, name = 'WEEK', 'Weekly, all models'
        elif kind == 'weekly_scoped':
            model = ((entry.get('scope') or {}).get('model') or {}).get('display_name')
            if not model:
                continue
            label, name = model.upper(), f'Weekly, {model}'
        else:
            continue
        found.append(dict(label=label, name=name, percent=round(float(entry.get('percent') or 0)),
                          severity=entry.get('severity') or 'normal', resets=entry.get('resets_at')))
    if not found and isinstance(data.get('seven_day'), dict):    # the older response shape
        week = data['seven_day']
        found.append(dict(label='WEEK', name='Weekly, all models', percent=round(float(week.get('utilization') or 0)),
                          severity='normal', resets=week.get('resets_at')))
    found.sort(key=lambda limit: limit['label'] != 'WEEK')
    return found


def fetch(timeout=15):
    """The current limits, or UsageError."""
    request = urllib.request.Request(URL, headers={
        'Authorization': 'Bearer ' + read_token(), 'anthropic-beta': 'oauth-2025-04-20',
        'Accept': 'application/json', 'User-Agent': 'Pepsi strip'})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.load(response)
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise UsageError('Open Claude Code to renew login', retry=120)
        if error.code == 429:
            raise UsageError('Usage check rate limited', retry=600)
        raise UsageError(f'Usage check failed ({error.code})')
    except (urllib.error.URLError, OSError, ValueError):
        raise UsageError('Usage check offline')
    found = limits(data)
    if not found:
        raise UsageError('No weekly limits on this plan', retry=1800)
    return found


def reset_words(resets, now=None):
    """When a limit starts afresh, in local time: "Sun 3 PM", or only the time when that is today."""
    try:
        at = datetime.fromisoformat(str(resets)).astimezone()
    except ValueError:
        return ''
    clock = (at.strftime('%I:%M %p') if at.minute else at.strftime('%I %p')).lstrip('0')
    return clock if at.date() == (now or datetime.now().astimezone()).date() else f'{at:%a} {clock}'


def share(path, found, error, at):
    """Leave the figures where the Stream Deck reads them, so one check serves both. at: when they were good."""
    told = dict(at=at, error=error, limits=[dict(name=limit['label'].capitalize(), left=max(0, min(100, 100-limit['percent'])),
                                                 resets=reset_words(limit['resets'])) for limit in found or []])
    path = Path(path)
    try:
        temp = path.with_suffix('.tmp')
        temp.write_text(json.dumps(told), encoding='utf-8')
        temp.replace(path)
    except OSError:
        pass  # next time
