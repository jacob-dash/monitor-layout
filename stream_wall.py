"""Self-hosted stream wall: eight live streams tiled on the right monitor, with a local control page."""
import argparse
import ctypes as c
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import time
import urllib.parse
import urllib.request

BASE = Path(__file__).resolve().parent
PAGES = BASE / 'stream-wall'
STATE = BASE / 'stream-wall-state.json'
STOP = BASE / 'stream-wall.stop'
LOG = BASE / 'stream-wall-error.log'
PORT, SLOTS = 8791, 8
ORIGINS = {f'http://localhost:{PORT}', f'http://127.0.0.1:{PORT}'}
# A separate browser profile, kept out of OneDrive, so the wall's autoplay
# settings and window never mix with everyday browsing.
PROFILE = Path(os.environ.get('LOCALAPPDATA', str(BASE))) / 'PepsiStreamWall' / 'edge-profile'
EDGE = [Path(os.environ.get(name, '')) / 'Microsoft/Edge/Application/msedge.exe'
        for name in ('ProgramFiles(x86)', 'ProgramFiles', 'LOCALAPPDATA')]
AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36'

lock = threading.Lock()
state = dict(version=1, layout='grid', audio=None, slots=[None]*SLOTS, auto=True, topics=['protest'], dismissed=[])
wall = None
found = {}  # topic -> live streams from the latest automatic search
wake = threading.Event()
AUTO_SECONDS = 300
pending = None  # set while empty slots wait for the AI picker's choice
picker_seen = 0.0  # when an AI picker last asked for work
PICKER_ALIVE, PICKER_WAIT = 90, 45
repeats = {}  # video id -> (time until which it is kept off the wall for repeating another tile's feed, its title)
panel_open = 0.0  # last time the wall page reported its picker panel open (it covers tiles)
REPEAT_SCORE, REPEAT_HOURS = 0.45, 2
WATCH_SAMPLES, WATCH_MAX_LAG, WATCH_EVERY, WATCH_SETTLE = 120, 45, 300, 30

def fetch(url):
    request = urllib.request.Request(url, headers={'User-Agent': AGENT, 'Accept-Language': 'en-US,en;q=0.8',
                                                   'Cookie': 'SOCS=CAI; CONSENT=YES+1'})
    with urllib.request.urlopen(request, timeout=10) as response:
        return response.read().decode('utf-8', 'replace')

def resolve(url, title=''):
    """Turn a pasted link into what the wall needs to embed it."""
    url = url.strip()
    if not re.match(r'https?://', url, re.I):
        url = 'https://'+url
    parsed = urllib.parse.urlparse(url)
    host = re.sub(r'^(www|m)\.', '', parsed.netloc.lower())
    parts = [part for part in parsed.path.split('/') if part]
    if host in ('youtube.com', 'youtu.be', 'youtube-nocookie.com'):
        video = None
        if host == 'youtu.be':
            video = parts[0] if parts else None
        elif parts[:1] == ['watch']:
            video = urllib.parse.parse_qs(parsed.query).get('v', [None])[0]
        elif len(parts) >= 2 and parts[0] in ('live', 'embed', 'shorts', 'v'):
            video = parts[1]
        elif parts:  # A channel link: use whatever it is streaming right now.
            page = fetch(url.rstrip('/') if parts[-1] == 'live' else url.rstrip('/')+'/live')
            found = re.search(r'<link rel="canonical" href="https://www\.youtube\.com/watch\?v=([\w-]{11})"', page)
            video = found.group(1) if found else None
        if not video or not re.fullmatch(r'[\w-]{11}', video):
            raise ValueError('No video found on that YouTube link (the channel may not be live).')
        if not title:
            try:
                info = json.loads(fetch('https://www.youtube.com/oembed?format=json&url=' +
                                        urllib.parse.quote(f'https://www.youtube.com/watch?v={video}', safe='')))
                title = f"{info.get('author_name', '')} — {info.get('title', '')}".strip(' —')
            except (OSError, ValueError):
                title = 'YouTube '+video
        return dict(kind='youtube', id=video, title=title, url=f'https://www.youtube.com/watch?v={video}')
    if host in ('twitch.tv', 'kick.com') and parts and re.fullmatch(r'\w+', parts[0]):
        kind = host.split('.')[0]
        return dict(kind=kind, id=parts[0].lower(), title=title or f'{parts[0]} ({kind.title()})', url=f'https://{host}/{parts[0]}')
    if not parsed.netloc or '.' not in parsed.netloc:
        raise ValueError('That does not look like a link.')
    return dict(kind='page', id=url, title=title or parsed.netloc, url=url)

def search(query):
    """Live YouTube streams matching the query, read from YouTube's own results page."""
    page = fetch('https://www.youtube.com/results?sp=EgJAAQ%253D%253D&search_query='+urllib.parse.quote_plus(query))
    found = re.search(r'var ytInitialData = (\{.*?\});</script>', page, re.S)
    if not found:
        raise ValueError('YouTube returned a page without results.')
    results = []
    def text(node):
        return (node or {}).get('simpleText') or ''.join(run.get('text', '') for run in (node or {}).get('runs', []))
    def walk(node):
        if isinstance(node, dict):
            video = node.get('videoRenderer')
            if isinstance(video, dict) and video.get('videoId'):
                results.append(dict(id=video['videoId'], title=text(video.get('title')),
                                    channel=text(video.get('ownerText')), viewers=text(video.get('viewCountText')),
                                    url='https://www.youtube.com/watch?v='+video['videoId']))
            else:
                for value in node.values():
                    walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    walk(json.loads(found.group(1)))
    return results[:30]

def viewers(item):
    found_number = re.search(r'([\d.,]+)\s*([KM]?)', item.get('viewers', ''))
    if not found_number or 'watching' not in item.get('viewers', ''):
        return -1  # Not live right now.
    try:
        return int(float(found_number.group(1).replace(',', ''))*{'': 1, 'K': 1000, 'M': 1000000}[found_number.group(2)])
    except ValueError:
        return -1

def still_live(video):
    try:
        return '"isLiveNow":true' in fetch('https://www.youtube.com/watch?v='+video)
    except OSError:
        return True  # A network hiccup is not a reason to drop a stream.

def matches_topic(item):
    # YouTube pads results with unrelated streams; this keeps the ones that name the topic.
    words = [word for word in item['topic'].lower().split() if len(word) > 2] or [item['topic'].lower()]
    return any(word in (item['title']+' '+item['channel']).lower() for word in words)

def candidates():
    """Live finds not on the wall yet, taking turns between topics, most-watched first. Call with the lock held."""
    queues = [list(found.get(topic, [])) for topic in state['topics']]
    now = time.time()
    for video in [video for video, (until, _) in repeats.items() if until < now]:
        del repeats[video]
    used = {slot['id'] for slot in state['slots'] if slot} | set(state['dismissed']) | set(repeats)
    return [queue[n] for n in range(max(map(len, queues), default=0)) for queue in queues
            if n < len(queue) and queue[n]['id'] not in used]

def fill(picks):
    """Put (item, reason) picks into the empty slots. Call with the lock held."""
    slots, changed = state['slots'], False
    used = {slot['id'] for slot in slots if slot}
    for item, why in picks:
        free = next((i for i in range(SLOTS) if not slots[i]), None)
        if free is None:
            break
        if item['id'] in used:
            continue
        used.add(item['id'])
        slots[free] = dict(kind='youtube', id=item['id'], url=item['url'], nonce=0, auto=True, channel=item['channel'],
                           title=f"{item['channel']} — {item['title']}", why=why)
        changed = True
    if changed:
        state['version'] += 1
        save()

def fill_default():
    """No AI picker answered: most-watched streams that name their topic, one per channel."""
    global pending
    with lock:
        pending = None
        channels = {slot.get('channel') for slot in state['slots'] if slot and slot.get('channel')}
        picks = []
        for item in candidates():
            if matches_topic(item) and item['channel'] not in channels:
                channels.add(item['channel'])
                picks.append((item, ''))
        fill(picks)

def auto_find():
    """Search every topic, drop automatic streams that ended, then fill the empty slots."""
    global pending
    with lock:
        topics, auto = list(state['topics']), state['auto']
        mine = [(i, slot['id']) for i, slot in enumerate(state['slots']) if slot and slot.get('auto')]
    for topic in topics:
        try:
            live = [dict(item, topic=topic, count=viewers(item)) for item in search(topic)]
            live = sorted((item for item in live if item['count'] >= 0), key=lambda item: -item['count'])
            if live or topic not in found:
                found[topic] = live  # An empty reply does not wipe earlier finds.
        except (OSError, ValueError):
            pass  # Keep the previous results for this topic.
    for topic in set(found)-set(topics):
        del found[topic]
    if not auto:
        pending = None
        return
    ended = [(i, video) for i, video in mine if not still_live(video)]
    with lock:
        slots = state['slots']
        for i, video in ended:
            if slots[i] and slots[i]['id'] == video and slots[i].get('auto'):
                slots[i] = None
                state['version'] += 1
                if state['audio'] == i:
                    state['audio'] = None
        if ended:
            save()
        waiting = bool(candidates()) and not all(slots)
        # An AI picker (NewsMap) that checked in recently gets a short while to choose;
        # fill_default takes over if it does not answer.
        if waiting and time.time()-picker_seen < PICKER_ALIVE:
            pending = pending or dict(deadline=time.time()+PICKER_WAIT)
            return
    fill_default()

def auto_loop():
    next_search = 0
    while True:
        try:
            if wake.is_set() or time.time() >= next_search:
                time.sleep(2)  # Let a burst of changes settle into one search.
                wake.clear()
                auto_find()
                next_search = time.time()+AUTO_SECONDS
            elif pending and time.time() >= pending['deadline']:
                fill_default()
        except Exception:
            import traceback
            LOG.write_text(traceback.format_exc())
            next_search = time.time()+60
        wake.wait(5)

def tiles(layout):
    """Each visible slot's rectangle as fractions (left, top, right, bottom) of the wall page."""
    if layout == 'focus':
        return {0: (0, 0, 1, .5), 1: (0, .5, .5, .75), 2: (.5, .5, 1, .75), 3: (0, .75, .5, 1), 4: (.5, .75, 1, 1)}
    return {i: (i % 2/2, i//2/4, i % 2/2+.5, i//2/4+.25) for i in range(SLOTS)}

def watch_repeats():
    """Outlets often carry the same camera feed. Compare what the tiles actually show and keep one of each.

    Once every few minutes, and shortly after a stream changes, the wall window is photographed once a second
    for two minutes. Each tile is reduced to a small brightness pattern; two tiles repeat each other when
    those patterns match closely at some time offset (restreams run seconds apart, with their own logos).
    Of a repeating set, a stream added by hand always stays; otherwise the one running furthest ahead stays,
    and the others are taken off for a couple of hours so the finder picks something different.
    """
    try:
        import numpy as np
        from PIL import Image
        import screen_layout as layout
        from ctypes import wintypes as w
    except ImportError:
        return  # Needs numpy and Pillow; without them the wall simply does not check.
    u, g = layout.u, layout.g
    for fn, args, result in ((u.GetWindowDC, [w.HWND], w.HDC), (u.ReleaseDC, [w.HWND, w.HDC], c.c_int),
                             (u.PrintWindow, [w.HWND, w.HDC, w.UINT], w.BOOL), (g.CreateCompatibleDC, [w.HDC], w.HDC),
                             (g.CreateCompatibleBitmap, [w.HDC, c.c_int, c.c_int], w.HBITMAP),
                             (g.SelectObject, [w.HDC, w.HGDIOBJ], w.HGDIOBJ), (g.DeleteDC, [w.HDC], w.BOOL),
                             (g.GetDIBits, [w.HDC, w.HBITMAP, w.UINT, w.UINT, c.c_void_p, c.c_void_p, w.UINT], c.c_int)):
        fn.argtypes, fn.restype = args, result

    def photograph():
        """The wall page as a greyscale image, or None when it cannot be read right now."""
        found_window = [win for win in layout.windows() if win['title'] == 'Stream Wall' and win['window_class'] == 'Chrome_WidgetWin_1']
        if len(found_window) != 1 or found_window[0]['minimized']:
            return None
        hwnd = found_window[0]['hwnd']
        outer = layout.bounds(hwnd, visible=False)
        page = layout.bounds(hwnd)
        try:  # The layout entry is the page area exactly (its title bar is trimmed away above it).
            saved = json.loads(layout.DEFAULT.read_text(encoding='utf-8'))
            page = next(entry['bounds'] for entry in saved['windows'] if entry.get('title') == 'Stream Wall')
        except (OSError, ValueError, KeyError, StopIteration):
            pass
        width, height = outer[2]-outer[0], outer[3]-outer[1]
        dc = u.GetWindowDC(hwnd)
        memory = g.CreateCompatibleDC(dc)
        bitmap = g.CreateCompatibleBitmap(dc, width, height)
        previous = g.SelectObject(memory, bitmap)
        try:
            if not u.PrintWindow(hwnd, memory, 2):  # 2: include GPU-drawn content such as video
                return None
            header = (c.c_uint32*10)(40, width, (-height) & 0xffffffff, 1 | (32 << 16), 0, 0, 0, 0, 0, 0)
            pixels = c.create_string_buffer(width*height*4)
            g.GetDIBits(memory, bitmap, 0, height, pixels, header, 0)
        finally:
            g.SelectObject(memory, previous)
            g.DeleteObject(bitmap)
            g.DeleteDC(memory)
            u.ReleaseDC(hwnd, dc)
        image = Image.frombuffer('RGB', (width, height), pixels, 'raw', 'BGRX', 0, 1)
        return image.crop((page[0]-outer[0], page[1]-outer[1], page[2]-outer[0], page[3]-outer[1])).convert('L')

    def showing():
        with lock:
            return state['layout'], {i: (slot['id'], slot['nonce']) for i, slot in enumerate(state['slots']) if slot}

    last_round, seen = 0.0, None
    while True:
        time.sleep(5)
        layout_name, before = showing()
        if before != seen:
            seen, changed_at = before, time.time()
        # Streams need a moment to start playing before they can be compared.
        settled = time.time()-changed_at >= WATCH_SETTLE
        due = settled and (time.time()-last_round >= WATCH_EVERY or changed_at > last_round)
        if not due or len(before) < 2 or time.time()-panel_open < 10:
            continue
        rects, started = tiles(layout_name), time.time()
        order = [i for i in rects if i in before]
        patterns = np.zeros((WATCH_SAMPLES, len(order), 13, 23), np.float32)
        usable = True
        for n in range(WATCH_SAMPLES):
            image = photograph()
            if image is None or time.time()-panel_open < 10 or showing() != (layout_name, before):
                usable = False  # Covered, closed or changed mid-way: try again later.
                break
            for k, i in enumerate(order):
                left, top, right, bottom = rects[i]
                tile = image.crop((int(left*image.width), int(top*image.height), int(right*image.width), int(bottom*image.height)))
                small = np.asarray(tile.resize((64, 36), Image.BILINEAR), np.float32)[5:31, 9:55]  # centre: no logos or tickers
                patterns[n, k] = small.reshape(13, 2, 23, 2).mean(axis=(1, 3))
            time.sleep(max(0, started+n+1-time.time()))
        last_round = time.time()
        if not usable:
            last_round -= WATCH_EVERY-60
            continue
        patterns -= patterns.mean(axis=(2, 3), keepdims=True)
        patterns /= np.sqrt((patterns**2).sum(axis=(2, 3), keepdims=True))+1e-6
        group = {i: i for i in order}  # union-find over slots
        delay = {i: 0 for i in order}  # seconds behind the first member of its set
        def root(i):
            while group[i] != i:
                i = group[i]
            return i
        for a in range(len(order)):
            for b in range(a+1, len(order)):
                best, best_lag = -1.0, 0
                for lag in range(-WATCH_MAX_LAG, WATCH_MAX_LAG+1):
                    x = patterns[max(0, lag):WATCH_SAMPLES+min(0, lag), a]
                    y = patterns[max(0, -lag):WATCH_SAMPLES+min(0, -lag), b]
                    score = float((x*y).sum(axis=(1, 2)).mean())
                    if score > best:
                        best, best_lag = score, lag
                if best >= REPEAT_SCORE:
                    if root(order[a]) != root(order[b]):
                        delay[order[b]] = delay[order[a]]-best_lag  # positive lag: a runs behind b
                    group[root(order[b])] = root(order[a])
        with lock:
            slots, dropped = state['slots'], False
            for leader in {root(i) for i in order}:
                members = [i for i in order if root(i) == leader and slots[i] and (slots[i]['id'], slots[i]['nonce']) == before[i]]
                if len(members) < 2:
                    continue
                kept_by_hand = [i for i in members if not slots[i].get('auto')]
                keep = kept_by_hand or [min(members, key=lambda i: delay[i])]
                for i in members:
                    if i not in keep:
                        repeats[slots[i]['id']] = (time.time()+REPEAT_HOURS*3600, slots[i]['title'])
                        slots[i], dropped = None, True
                        if state['audio'] == i:
                            state['audio'] = None
            if dropped:
                state['version'] += 1
                save()
        if dropped:
            wake.set()  # Find something different for the freed tiles.

def dismiss(slot):
    # A stream the user removed should not be picked automatically again.
    if slot and slot.get('auto'):
        state['dismissed'] = (state['dismissed']+[slot['id']])[-300:]

def public_state():
    # What the pages see: the saved state plus whether an AI picker is choosing replacements.
    return dict(state, ai=time.time()-picker_seen < PICKER_ALIVE, choosing=bool(pending),
                repeats=sum(1 for until, _ in list(repeats.values()) if until > time.time()))

def save():
    temporary = STATE.with_suffix('.tmp')
    # Feeds taken off as repeats are remembered across restarts too.
    temporary.write_text(json.dumps(dict(state, repeats=repeats), indent=2), encoding='utf-8')
    temporary.replace(STATE)

def open_wall():
    global wall
    if wall and wall.poll() is None:
        return
    edge = next((path for path in EDGE if path.is_file()), None)
    if not edge:
        raise ValueError('Microsoft Edge was not found.')
    PROFILE.mkdir(parents=True, exist_ok=True)
    # The layout lock (screen_layout.py watch) moves this window into its saved tile.
    wall = subprocess.Popen([str(edge), f'--app=http://localhost:{PORT}/wall', f'--user-data-dir={PROFILE}',
                             '--autoplay-policy=no-user-gesture-required', '--no-first-run',
                             '--no-default-browser-check', '--hide-crash-restore-bubble',
                             # Keep this throwaway profile signed out of the Microsoft account.
                             '--disable-sync', '--disable-features=msImplicitSignin',
                             '--window-position=5760,0', '--window-size=1280,1392'])

def act(request):
    """Apply one change from the control page."""
    do = request.get('do')
    slot = request.get('slot')
    if do in ('set', 'clear', 'reload', 'swap', 'audio') and slot is not None \
            and not (isinstance(slot, int) and 0 <= slot < SLOTS):
        raise ValueError('Unknown slot.')
    if do == 'open':
        open_wall()
        return
    if do == 'pick':
        global pending
        with lock:
            # Only streams from the list that was offered can be chosen.
            offered = {item['id']: item for item in candidates()}
            picks = [(offered[pick['id']], str(pick.get('why', ''))[:160]) for pick in request.get('picks', [])[:SLOTS]
                     if isinstance(pick, dict) and pick.get('id') in offered]
            pending = None
            fill(picks)
        return
    if do == 'set':
        resolved = resolve(str(request.get('url', '')), str(request.get('title', ''))[:200])  # may use the network
    with lock:
        slots = state['slots']
        if do == 'set':
            dismiss(slots[slot])
            slots[slot] = dict(resolved, nonce=0, auto=False, channel=str(request.get('channel', ''))[:200])
            if state['audio'] == slot:
                state['audio'] = None  # New streams always start muted.
        elif do == 'clear':
            dismiss(slots[slot])
            slots[slot] = None
            if state['audio'] == slot:
                state['audio'] = None
        elif do == 'clear_all':
            for old in slots:
                dismiss(old)
            state['slots'], state['audio'] = [None]*SLOTS, None
        elif do == 'auto':
            state['auto'] = bool(request.get('on'))
        elif do == 'topics':
            topics = [str(topic).strip()[:80] for topic in request.get('topics', []) if str(topic).strip()]
            state['topics'] = list(dict.fromkeys(topics))[:8]
        elif do == 'reload' and slots[slot]:
            slots[slot]['nonce'] += 1
        elif do == 'swap':
            other = request.get('other')
            if not (isinstance(other, int) and 0 <= other < SLOTS):
                raise ValueError('Unknown slot.')
            slots[slot], slots[other] = slots[other], slots[slot]
            state['audio'] = {slot: other, other: slot}.get(state['audio'], state['audio'])
        elif do == 'audio':
            state['audio'] = slot
        elif do == 'layout' and request.get('layout') in ('grid', 'focus'):
            state['layout'] = request['layout']
        state['version'] += 1
        save()
    if do in ('clear', 'clear_all', 'auto', 'topics'):
        wake.set()  # Refill or re-search right away.

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *unused):
        pass

    def reply(self, status, body, kind='application/json'):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

    def trusted(self):
        # Local pages only: refuse other sites' scripts and rebound host names.
        host = 'http://'+self.headers.get('Host', '')
        origin = self.headers.get('Origin')
        return host in ORIGINS and (origin is None or origin in ORIGINS)

    def do_GET(self):
        if not self.trusted():
            return self.reply(403, dict(error='Forbidden'))
        url = urllib.parse.urlparse(self.path)
        try:
            if url.path in ('/', '/wall'):
                page = PAGES / ('wall.html' if url.path == '/wall' else 'control.html')
                return self.reply(200, page.read_bytes(), 'text/html; charset=utf-8')
            asset = re.fullmatch(r'/([\w-]+\.(css|js))', url.path)
            if asset and (PAGES / asset.group(1)).is_file():
                kind = 'text/css' if asset.group(2) == 'css' else 'text/javascript'
                return self.reply(200, (PAGES / asset.group(1)).read_bytes(), kind+'; charset=utf-8')
            if url.path == '/api/state':
                if 'panel=1' in url.query:
                    global panel_open
                    panel_open = time.time()  # The wall's picker panel is covering tiles right now.
                with lock:
                    return self.reply(200, public_state())
            if url.path == '/api/found':
                merged = sorted((dict(item, match=matches_topic(item)) for items in list(found.values()) for item in items),
                                key=lambda item: (not item['match'], -item['count']))
                return self.reply(200, dict(results=merged[:40]))
            if url.path == '/api/pending':
                # Asked by the AI picker; the question itself tells the wall a picker is running.
                global picker_seen
                picker_seen = time.time()
                with lock:
                    need = sum(1 for slot in state['slots'] if not slot) if pending else 0
                    return self.reply(200, dict(
                        need=need, topics=state['topics'],
                        current=[dict(title=slot['title'], channel=slot.get('channel', '')) for slot in state['slots'] if slot],
                        # Streams taken off because their picture matched a tile that is still on the wall.
                        repeated=[title for _, title in list(repeats.values())[-12:]],
                        candidates=[{key: item[key] for key in ('id', 'title', 'channel', 'viewers', 'topic')}
                                    for item in candidates()[:40]] if need else []))
            if url.path == '/api/search':
                query = urllib.parse.parse_qs(url.query).get('q', [''])[0].strip()
                return self.reply(200, dict(results=search(query) if query else []))
            self.reply(404, dict(error='Not found'))
        except (OSError, ValueError) as error:
            self.reply(502, dict(error=str(error)))

    def do_POST(self):
        if not self.trusted() or self.path != '/api/action':
            return self.reply(403, dict(error='Forbidden'))
        try:
            act(json.loads(self.rfile.read(min(int(self.headers.get('Content-Length', 0)), 65536))))
            with lock:
                self.reply(200, public_state())
        except (OSError, ValueError, TypeError) as error:
            self.reply(400, dict(error=str(error)))

def guarded(work):
    try:
        work()
    except Exception:
        import traceback
        LOG.write_text(traceback.format_exc())

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stop', action='store_true')
    parser.add_argument('--no-wall', action='store_true', help='Serve the pages without opening the wall window')
    args = parser.parse_args()
    if args.stop:
        STOP.touch()
        return
    kernel = c.WinDLL('kernel32', use_last_error=True)
    kernel.CreateMutexW.restype = c.c_void_p
    kernel.CreateMutexW(None, False, 'Local\\PepsiStreamWall')
    if c.get_last_error() == 183:
        return
    STOP.unlink(missing_ok=True)
    try:
        if STATE.exists():
            saved = json.loads(STATE.read_text(encoding='utf-8'))
            if len(saved.get('slots', [])) == SLOTS:
                state.update(saved)
                kept = state.pop('repeats', None)
                if isinstance(kept, dict):
                    repeats.update({video: tuple(entry) for video, entry in kept.items() if isinstance(entry, list) and len(entry) == 2})
        state['audio'] = None  # Every start is silent until a slot is given sound.
        server = ThreadingHTTPServer(('127.0.0.1', PORT), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        threading.Thread(target=auto_loop, daemon=True).start()
        threading.Thread(target=guarded, args=(watch_repeats,), daemon=True).start()
        if not args.no_wall:
            open_wall()
        while not STOP.exists():
            time.sleep(1)
        server.shutdown()
    except Exception:
        import traceback
        LOG.write_text(traceback.format_exc())
        raise
    finally:
        if wall and wall.poll() is None:
            wall.terminate()

if __name__ == '__main__':
    main()
