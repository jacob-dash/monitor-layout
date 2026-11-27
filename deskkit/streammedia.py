"""Small live HLS players: resolve public YouTube feeds and proxy their media locally.

No video is decoded, transcoded, or saved here. Signed proxy links are limited to
Google's video CDN; they cannot be used as an arbitrary URL fetcher.
"""
import gzip
import hashlib
import hmac
import io
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request


HEIGHTS = (360, 480, 720, 1080)
MAX_MANIFEST = 4 * 1024 * 1024
_secret = os.urandom(32)
_lock = threading.Lock()
_resolvers = threading.BoundedSemaphore(2)
_cache, _pending = {}, {}


def allowed(url):
    parsed = urllib.parse.urlsplit(url)
    return (parsed.scheme == 'https' and parsed.hostname is not None
            and parsed.hostname.endswith('.googlevideo.com')
            and parsed.port in (None, 443) and not parsed.username and not parsed.password)


def media_url(url):
    if not allowed(url):
        raise ValueError('Unsupported media host.')
    signature = hmac.new(_secret, url.encode(), hashlib.sha256).hexdigest()
    return '/api/media?' + urllib.parse.urlencode(dict(url=url, sig=signature))


def verified_url(query):
    url, signature = query.get('url', [''])[0], query.get('sig', [''])[0]
    expected = hmac.new(_secret, url.encode(), hashlib.sha256).hexdigest()
    if not re.fullmatch(r'[0-9a-f]{64}', signature) or not hmac.compare_digest(signature, expected) or not allowed(url):
        raise ValueError('Invalid media link.')
    return url


def select_formats(info, height):
    if not info.get('is_live'):
        raise ValueError('This source needs its original player.')
    formats = [f for f in info.get('formats', []) if f.get('protocol') in ('m3u8', 'm3u8_native')
               and allowed(f.get('url', '')) and not f.get('has_drm')]
    video = [f for f in formats if str(f.get('vcodec', '')).startswith('avc1') and f.get('height')]
    if not video:
        raise ValueError('No compatible live video feed.')
    within = [f for f in video if f['height'] <= height]
    chosen = max(within, key=lambda f: (f['height'], -(f.get('fps') or 30))) if within else min(video, key=lambda f: f['height'])
    audio = [f for f in formats if f.get('vcodec') == 'none' and f.get('acodec') != 'none']
    separate = max(audio, key=lambda f: f.get('abr') or f.get('tbr') or 0) if audio else None
    if chosen.get('acodec') == 'none' and not separate:
        raise ValueError('No compatible live audio feed.')
    return chosen, separate if chosen.get('acodec') == 'none' else None


def extract(video):
    # A child exits after resolving: its extractor/JavaScript heaps do not stay in
    # the wall process. Ignore user download configuration and never use cookies.
    python = sys.executable
    if python.lower().endswith('pythonw.exe'):
        python = python[:-11] + 'python.exe'
    command = [python, '-m', 'yt_dlp', '--ignore-config', '--no-playlist', '--skip-download',
               '--dump-single-json', '--socket-timeout', '8', '--retries', '0',
               '--extractor-retries', '0', '--js-runtimes', 'node',
               'https://www.youtube.com/watch?v=' + video]
    try:
        if not _resolvers.acquire(timeout=12):
            raise ValueError('Live feed lookup is busy.')
        try:
            result = subprocess.run(command, capture_output=True, text=True, encoding='utf-8',
                                    timeout=35, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        finally:
            _resolvers.release()
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ValueError('Live feed lookup timed out.') from error
    if result.returncode:
        raise ValueError('Live feed lookup failed; use the original player.')
    info = json.loads(result.stdout)
    # Keep only the tiny fields playback needs, not descriptions or full metadata.
    keys = ('url', 'protocol', 'height', 'width', 'fps', 'vcodec', 'acodec', 'abr', 'tbr', 'has_drm')
    return dict(is_live=info.get('is_live'), formats=[{k: f[k] for k in keys if k in f} for f in info.get('formats', [])])


def resolve(video, height):
    if not re.fullmatch(r'[\w-]{11}', video) or height not in HEIGHTS:
        raise ValueError('Unknown live source or quality.')
    with _lock:
        cached = _cache.get(video)
        if cached and cached[0] > time.monotonic():
            if isinstance(cached[1], str):
                raise ValueError(cached[1])
            return select_formats(cached[1], height)
        event = _pending.get(video)
        leader = event is None
        if leader:
            event = _pending[video] = threading.Event()
    if not leader:
        if not event.wait(40):
            raise ValueError('Live feed lookup is busy.')
        return resolve(video, height)
    try:
        info = extract(video)
        lifetime = 2 * 3600
    except (OSError, ValueError) as error:
        info, lifetime = str(error), 60
    finally:
        # Release every waiter, including when a resolver unexpectedly fails.
        with _lock:
            if 'info' in locals():
                _cache[video] = (time.monotonic() + lifetime, info)
                while len(_cache) > 16:
                    del _cache[next(iter(_cache))]
            _pending.pop(video, None)
            event.set()
    if isinstance(info, str):
        raise ValueError(info)
    return select_formats(info, height)


def invalidate(video):
    with _lock:
        _cache.pop(video, None)


def master(video, height):
    picture, audio = resolve(video, height)
    lines = ['#EXTM3U', '#EXT-X-VERSION:3']
    audio_attr = ''
    if audio:
        lines.append('#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="sound",NAME="Live",DEFAULT=YES,AUTOSELECT=YES,URI="' + media_url(audio['url']) + '"')
        audio_attr = ',AUDIO="sound"'
    bandwidth = int((picture.get('tbr') or 1500) * 1000 + 192000)
    codec = picture['vcodec'] + ',mp4a.40.2'
    lines.append(f'#EXT-X-STREAM-INF:BANDWIDTH={bandwidth},RESOLUTION={picture.get("width", 854)}x{picture["height"]},CODECS="{codec}"{audio_attr}')
    lines.append(media_url(picture['url']))
    return '\n'.join(lines) + '\n'


def playlist(text, base, keep=12):
    """Keep a small live window, with the correct sequence and encryption state."""
    lines = text.splitlines()
    segments = [i for i, line in enumerate(lines) if line.strip() and not line.startswith('#')]
    if len(segments) > keep and '#EXT-X-ENDLIST' not in lines and '#EXT-X-STREAM-INF:' not in text:
        removed = len(segments) - keep
        cut = segments[removed - 1] + 1
        prefix = lines[:cut]
        header = [line for line in prefix if line == '#EXTM3U' or line.startswith(
            ('#EXT-X-VERSION:', '#EXT-X-TARGETDURATION:', '#EXT-X-INDEPENDENT-SEGMENTS'))]
        sequence = next((int(line.split(':', 1)[1]) for line in prefix if line.startswith('#EXT-X-MEDIA-SEQUENCE:')), 0)
        discontinuity = next((int(line.split(':', 1)[1]) for line in prefix if line.startswith('#EXT-X-DISCONTINUITY-SEQUENCE:')), 0)
        header += [f'#EXT-X-MEDIA-SEQUENCE:{sequence + removed}',
                   f'#EXT-X-DISCONTINUITY-SEQUENCE:{discontinuity + prefix.count("#EXT-X-DISCONTINUITY")}']
        for tag in ('#EXT-X-KEY:', '#EXT-X-MAP:'):
            current = next((line for line in reversed(prefix) if line.startswith(tag)), None)
            if current:
                header.append(current)
        lines = header + lines[cut:]
    rewritten = []
    for line in lines:
        if line and not line.startswith('#'):
            line = media_url(urllib.parse.urljoin(base, line))
        else:
            line = re.sub(r'URI="([^"]+)"', lambda match: 'URI="' + media_url(urllib.parse.urljoin(base, match[1])) + '"', line)
        rewritten.append(line)
    return '\n'.join(rewritten) + '\n'


class _CDNRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed(newurl):
            raise ValueError('Unsupported media redirect.')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def proxy(handler, query):
    url = verified_url(query)
    headers = {'User-Agent': 'Mozilla/5.0', 'Accept-Encoding': 'gzip'}
    if handler.headers.get('Range'):
        headers['Range'] = handler.headers['Range']
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.build_opener(_CDNRedirect).open(request, timeout=12) as response:
        kind = response.headers.get('Content-Type', 'application/octet-stream')
        is_playlist = 'mpegurl' in kind.lower() or urllib.parse.urlsplit(url).path.endswith('.m3u8')
        if is_playlist:
            data = response.read(MAX_MANIFEST + 1)
            if len(data) > MAX_MANIFEST:
                raise ValueError('Live playlist is too large.')
            if response.headers.get('Content-Encoding') == 'gzip':
                with gzip.GzipFile(fileobj=io.BytesIO(data)) as compressed:
                    data = compressed.read(MAX_MANIFEST + 1)
                if len(data) > MAX_MANIFEST:
                    raise ValueError('Live playlist is too large.')
            return handler.reply(200, playlist(data.decode('utf-8'), response.url).encode(), 'application/vnd.apple.mpegurl')
        handler.send_response(response.status)
        handler.send_header('Content-Type', kind)
        handler.send_header('Cache-Control', 'no-store')
        for name in ('Content-Length', 'Content-Range', 'Accept-Ranges', 'Content-Encoding'):
            if response.headers.get(name):
                handler.send_header(name, response.headers[name])
        handler.end_headers()
        # Stream in small chunks. Do not retain segments or an unbounded download.
        try:
            for _ in range(1024):
                chunk = response.read(32768)
                if not chunk:
                    break
                handler.wfile.write(chunk)
        except OSError:
            handler.close_connection = True
