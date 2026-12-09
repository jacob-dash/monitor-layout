"""Small live HLS players: resolve public YouTube feeds and proxy their media locally.

No video is decoded, transcoded, or saved here. Signed proxy links are limited to
Google's video CDN; they cannot be used as an arbitrary URL fetcher.
"""
import contextlib
import gzip
import hashlib
import hmac
import http.client
import io
import json
import os
import re
import ssl
import subprocess
import sys
import threading
import time
import urllib.parse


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


# Upstream connections are kept open and reused, a few per CDN host: a live tile asks for a playlist and a
# segment every few seconds, and a new TLS connection (plus a new SSL context) for each one cost ~45 ms of CPU.
# A connection is used by one request at a time; it goes back to the pool only after its response was read in
# full and the server did not ask to close it.
_tls = ssl.create_default_context()
_idle, _idle_lock = {}, threading.Lock()   # host -> [(connection, last used)], least recently used host first
IDLE_PER_HOST, IDLE_HOSTS, IDLE_SECONDS, TIMEOUT = 4, 24, 50, 12
REDIRECTS = (301, 302, 303, 307, 308)


def _connection(host):
    """An idle connection to host, and whether it was reused (it may have been closed by the server since)."""
    now, found, stale = time.monotonic(), None, []
    with _idle_lock:
        spare = _idle.pop(host, [])
        stale = [connection for connection, used in spare if now - used >= IDLE_SECONDS]
        fresh = [(connection, used) for connection, used in spare if now - used < IDLE_SECONDS]
        if fresh:
            found = fresh.pop()[0]
        if fresh:
            _idle[host] = fresh
    for connection in stale:
        connection.close()
    if found:
        return found, True
    return http.client.HTTPSConnection(host, timeout=TIMEOUT, context=_tls), False


def _release(host, connection, response):
    """Keep the connection for the next request if its response was read to the end; otherwise close it."""
    if not response.isclosed() or response.will_close:
        connection.close()
        return
    extra = []
    with _idle_lock:
        spare = _idle.pop(host, [])
        if len(spare) < IDLE_PER_HOST:
            spare.append((connection, time.monotonic()))
        else:
            extra.append(connection)
        _idle[host] = spare
        while len(_idle) > IDLE_HOSTS:
            extra += [old for old, _ in _idle.pop(next(iter(_idle)))]
    for old in extra:
        old.close()


def _send(host, target, headers):
    """GET target on host. A reused connection the server has dropped is retried once on a new one."""
    connection, reused = _connection(host)
    while True:
        try:
            connection.request('GET', target, headers=headers)
            return connection, connection.getresponse()
        except (OSError, http.client.HTTPException) as error:
            connection.close()
            if not reused:
                if isinstance(error, OSError):
                    raise
                raise OSError(f'Media request failed: {error!r}') from error
            connection, reused = http.client.HTTPSConnection(host, timeout=TIMEOUT, context=_tls), False


@contextlib.contextmanager
def _fetch(url, headers):
    """Open url, following redirects within Google's video CDN (as urllib did, up to 10), and yield the
    response and its final URL. Anything but a 2xx answer raises OSError, as urllib's HTTPError did."""
    for _ in range(11):
        parts = urllib.parse.urlsplit(url)
        host = parts.hostname
        connection, response = _send(host, (parts.path or '/') + ('?' + parts.query if parts.query else ''), headers)
        if response.status in REDIRECTS:
            location = response.getheader('Location') or response.getheader('URI')
            try:
                response.read(65536)  # a redirect's body is tiny; drained, the connection can be reused
            except (OSError, http.client.HTTPException):
                pass
            _release(host, connection, response)
            if not location:
                raise OSError(f'HTTP Error {response.status}: redirect without a location')
            url = urllib.parse.urljoin(url, location)
            if not allowed(url):
                raise ValueError('Unsupported media redirect.')
            continue
        if not 200 <= response.status < 300:
            connection.close()
            raise OSError(f'HTTP Error {response.status}: {response.reason}')
        try:
            yield response, url
        finally:
            _release(host, connection, response)
        return
    raise OSError('Too many media redirects.')


def proxy(handler, query):
    url = verified_url(query)
    headers = {'User-Agent': 'Mozilla/5.0', 'Accept-Encoding': 'gzip'}
    if handler.headers.get('Range'):
        headers['Range'] = handler.headers['Range']
    with _fetch(url, headers) as (response, final_url):
        kind = response.headers.get('Content-Type', 'application/octet-stream')
        is_playlist = 'mpegurl' in kind.lower() or urllib.parse.urlsplit(url).path.endswith('.m3u8')
        if is_playlist:
            try:
                data = response.read(MAX_MANIFEST + 1)
            except http.client.HTTPException as error:
                raise OSError(f'Live playlist could not be read: {error!r}') from error
            if len(data) > MAX_MANIFEST:
                raise ValueError('Live playlist is too large.')
            if response.headers.get('Content-Encoding') == 'gzip':
                with gzip.GzipFile(fileobj=io.BytesIO(data)) as compressed:
                    data = compressed.read(MAX_MANIFEST + 1)
                if len(data) > MAX_MANIFEST:
                    raise ValueError('Live playlist is too large.')
            return handler.reply(200, playlist(data.decode('utf-8'), final_url).encode(), 'application/vnd.apple.mpegurl')
        length = response.headers.get('Content-Length')
        handler.send_response(response.status)
        handler.send_header('Content-Type', kind)
        handler.send_header('Cache-Control', 'no-store')
        for name in ('Content-Length', 'Content-Range', 'Accept-Ranges', 'Content-Encoding'):
            if response.headers.get(name):
                handler.send_header(name, response.headers[name])
        # No length to pass on (the CDN answers segments chunked): send it on chunked too, so the page's
        # connection stays open for the next request. Over HTTP/1.0 the end is marked by closing instead.
        chunked = not length and handler.request_version == 'HTTP/1.1' and handler.protocol_version == 'HTTP/1.1'
        if chunked:
            handler.send_header('Transfer-Encoding', 'chunked')
        elif not length:
            handler.send_header('Connection', 'close')
            handler.close_connection = True
        handler.end_headers()
        # Stream in small chunks. Do not retain segments or an unbounded download.
        try:
            for _ in range(1024):
                chunk = response.read(32768)
                if not chunk:
                    if chunked:
                        handler.wfile.write(b'0\r\n\r\n')
                    break
                handler.wfile.write(b'%x\r\n%s\r\n' % (len(chunk), chunk) if chunked else chunk)
            else:
                handler.close_connection = True  # cut short: the rest of the body was not sent
        except (OSError, http.client.HTTPException):
            handler.close_connection = True

