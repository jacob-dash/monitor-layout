"""Self-hosted stream wall: eight live streams tiled on the right monitor, with a local control page."""
import argparse
import ctypes as c
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request

from deskkit import app, net, registry, store, streammedia, wallwindow, win
from deskkit.localserver import LocalHandler

BASE = Path(__file__).resolve().parent
PAGES = BASE / 'stream-wall'
STATE = BASE / 'stream-wall-state.json'
STOP = BASE / 'stream-wall.stop'
LOG = BASE / 'stream-wall-error.log'
EVENTS = BASE / 'stream-wall.log'  # black-out cover changes and how many players the wall page has loaded
PORT, SLOTS = registry.PORTS['stream_wall'], 8

lock = threading.Lock()
state = dict(version=1, layout='grid', audio=None, slots=[None]*SLOTS, auto=True, topics=['protest'], dismissed=[],
             related={}, blocked=[], sound_seq=0, playback='efficient', quality=480)
# related: topic -> dict(queries=[extra search phrases], at=when they were suggested)
# blocked: channel names or title phrases that are never shown
# sound_seq: counts sound commands from the control page, so the wall applies each one exactly once
starved = False  # open slots and nothing left to put in them: time to widen the search
RELATED_HOURS = 6
found = {}  # topic -> live streams from the latest automatic search
wake = threading.Event()
AUTO_SECONDS = 300
pending = None  # set while empty slots wait for the AI picker's choice
picker_seen = 0.0  # when an AI picker last asked for work
PICKER_ALIVE, PICKER_WAIT = 90, 45
repeats = {}  # video id -> (time until which it is kept off the wall for repeating another tile's feed, its title)
capture = None  # set by the repeat watcher once it can photograph the wall window
descriptions = {}  # video id -> the start of its description, fetched once
LOCATE_TRIES, LOCATE_AFTER = 2, 25  # attempts at naming a stream's place; seconds on the wall before a picture is worth taking
stalled = {}  # video id -> time until which it is kept off the wall for showing a frozen picture
dead = {}  # video id -> time until which it is kept off the wall for being ended, unavailable or stuck
DEAD_HOURS, STUCK_LIMIT, STUCK_WINDOW = 12, 4, 600  # at most this many "stuck" removals per window of seconds
stuck_times = []
# Sources NewsMap hands over besides what the YouTube search finds: public cameras next to severe events on its
# map, and launch webcasts. The list is replaced every couple of minutes; a camera stays while it is still on it.
offers, offers_at, camera_limit = [], 0.0, 2
OFFER_SECONDS = 600
covered = False  # a black-out cover (Home, or Page Down for every monitor) hides the wall: its page unloads every player
players = None  # how many players the wall page last said it has loaded
player_status = []  # bounded diagnostic snapshots from the wall, never persisted
panel_open = 0.0  # last time the wall page reported its picker panel open (it covers tiles)
REPEAT_SCORE, REPEAT_HOURS = 0.45, 2
STILL_CHANGE, STILL_MINUTES = 0.5, 30  # average brightness change per second below which a tile counts as frozen
WATCH_SAMPLES, WATCH_MAX_LAG, WATCH_EVERY, WATCH_SETTLE = 120, 45, 300, 30
# Local pages offered under "Dashboards" on the control page. They go on a slot like any pasted page: shown whole
# (scaled to the tile, not cropped), without a place label, and never taken off by the automatic finder.
NOVA = f"http://127.0.0.1:{registry.PORTS['nova']}"
DASHBOARDS = [
    dict(title='Status', url=NOVA+'/status', by='Nova', about='Public status page: grouped health and response times'),
    dict(title='App Monitor', url=NOVA+'/dashboard', by='Nova', about='Service health and response times'),
    dict(title='Research', url=NOVA+'/research', by='Nova', about='Open investigations'),
]

def fetch(url):
    """A page's text, asked for in English and with YouTube's consent screen already answered."""
    return net.get(url, {'Accept-Language': 'en-US,en;q=0.8', 'Cookie': 'SOCS=CAI; CONSENT=YES+1'}).decode('utf-8', 'replace')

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
    if not parsed.netloc or ('.' not in parsed.netloc and parsed.hostname != 'localhost'):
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

def cams(place):
    """Live cameras for a place anywhere in the world: several phrasings searched at once, and only the streams
    that name the place kept, because YouTube pads short result lists with cameras from elsewhere."""
    words = [word for word in re.findall(r'\w+', place.lower()) if len(word) > 2]
    if not words:
        return []
    merged, workers = {}, []
    def one(phrase):
        try:
            for item in search(phrase):
                merged.setdefault(item['id'], item)
        except (OSError, ValueError):
            pass
    for phrase in (place+' live cam', place+' webcam', place+' live camera 24/7', place+' live', place, place+' live stream', place+' city view live'):
        workers.append(threading.Thread(target=one, args=(phrase,), daemon=True))
        workers[-1].start()
    for worker in workers:
        worker.join(25)
    named = [item for item in list(merged.values())
             if all(word in (item['title']+' '+item['channel']).lower() for word in words)
             and not is_blocked(item['channel'], item['title'])]
    return sorted(named, key=lambda item: -viewers(item))[:30]

def viewers(item):
    found_number = re.search(r'([\d.,]+)\s*([KM]?)', item.get('viewers', ''))
    if not found_number or 'watching' not in item.get('viewers', ''):
        return -1  # Not live right now.
    try:
        return int(float(found_number.group(1).replace(',', ''))*{'': 1, 'K': 1000, 'M': 1000000}[found_number.group(2)])
    except ValueError:
        return -1

def describe(video):
    """The opening of a video's own description; it often says where the stream is from."""
    if video not in descriptions:
        text = ''
        try:
            hit = re.search(r'"shortDescription":"((?:[^"\\]|\\.)*)"', fetch('https://www.youtube.com/watch?v='+video))
            text = json.loads('"'+hit.group(1)+'"') if hit else ''
        except (OSError, ValueError):
            pass
        descriptions[video] = ' '.join(text.split())[:500]
    return descriptions[video]

def unlocated():
    """Streams whose place is still unknown and worth another look. Call with the lock held."""
    if covered:
        return []  # Nothing is playing under the cover, so there is no picture to read a place from.
    return [(i, slot) for i, slot in enumerate(state['slots'])
            if slot and slot['kind'] == 'youtube' and not slot.get('place') and slot.get('place_tries', 0) < LOCATE_TRIES
            and time.time()-slot.get('since', 0) >= LOCATE_AFTER]

def health(video):
    """What YouTube's own page says about a video: 'live', 'ended' (a broadcast that is over or offline), 'gone'
    (unavailable, private or removed), 'video' (an ordinary upload), or None when the page tells nothing."""
    try:
        page = fetch('https://www.youtube.com/watch?v='+video)
    except OSError:
        return None  # A network hiccup is not a reason to drop a stream.
    playable = re.search(r'"playabilityStatus":\{"status":"(\w+)"(?:,"reason":"([^"]*)")?', page)
    status, reason = playable.groups('') if playable else ('', '')
    # "Video unavailable", a removed video, a recording that is not available. A sign-in wall is only a dead
    # video when it says private: YouTube also shows one to visitors it suspects of being a robot.
    if status in ('ERROR', 'UNPLAYABLE') or (status == 'LOGIN_REQUIRED' and 'private' in reason.lower()):
        return 'gone'
    if status == 'LIVE_STREAM_OFFLINE':
        return 'ended'  # The broadcast is still open but nothing is being sent: the player shows "offline".
    # The page also lists other videos, each with its own live flag; read this video's own broadcast details.
    own = re.search(r'"liveBroadcastDetails":\{"isLiveNow":(true|false)', page)
    if own:
        return 'live' if own.group(1) == 'true' else 'ended'
    return 'video' if '"videoDetails"' in page else None

def retire(i, why):
    """Take a dead stream off the wall and keep it from being picked again. Call with the lock held."""
    slot = state['slots'][i]
    dead[slot['id']] = time.time()+DEAD_HOURS*3600
    if 'unavailable' in why:
        # It may still be listed as live (embedding switched off, say), so the search would offer it again.
        state['dismissed'] = (state['dismissed']+[slot['id']])[-300:]
    state['slots'][i] = None
    if state['audio'] == i:
        state['audio'] = None
    state['version'] += 1
    note(f"slot {i+1} freed ({why}): {slot['id']} {slot['title']}".encode('ascii', 'replace').decode())

def matches_topic(item):
    if item.get('offered'):
        return True  # Chosen by NewsMap for a reason of its own, not by a search phrase.
    # YouTube pads results with unrelated streams; this keeps the ones that name the topic.
    phrases = [item['topic']] + state['related'].get(item['topic'], {}).get('queries', [])
    words = {word for phrase in phrases for word in phrase.lower().split() if len(word) > 3 and word != 'live'} or {item['topic'].lower()}
    return any(word in (item['title']+' '+item['channel']).lower() for word in words)

def is_blocked(*texts):
    """True when a channel name or title contains one of the phrases the user never wants to see."""
    joined = ' '.join(texts).lower()
    return any(phrase.lower() in joined for phrase in state['blocked'])

def candidates():
    """Live finds not on the wall yet, taking turns between topics, most-watched first. Call with the lock held."""
    queues = [list(found.get(topic, [])) for topic in state['topics']]
    now = time.time()
    if now-offers_at < OFFER_SECONDS:
        # Offered sources go first; cameras only up to the number of camera tiles allowed at once.
        room = max(0, camera_limit-sum(1 for slot in state['slots'] if slot and slot.get('auto') and slot['kind'] == 'camera'))
        queues.insert(0, [item for item in offers if item['kind'] != 'camera'] +
                      [item for item in offers if item['kind'] == 'camera'][:room])
    for video in [video for video, (until, _) in repeats.items() if until < now]:
        del repeats[video]
    for kept in (stalled, dead):
        for video in [video for video, until in kept.items() if until < now]:
            del kept[video]
    used = {slot['id'] for slot in state['slots'] if slot} | set(state['dismissed']) | set(repeats) | set(stalled) | set(dead)
    return [queue[n] for n in range(max(map(len, queues), default=0)) for queue in queues
            if n < len(queue) and queue[n]['id'] not in used and not is_blocked(queue[n]['channel'], queue[n]['title'])]

def fill(picks):
    """Put (item, reason, place) picks into the empty slots. Call with the lock held.

    A slot without a "place" key has not been located yet; the picker is asked for it (see /api/pending)."""
    slots, changed = state['slots'], False
    used = {slot['id'] for slot in slots if slot}
    for item, why, *where in picks:
        free = next((i for i in range(SLOTS) if not slots[i]), None)
        if free is None:
            break
        if item['id'] in used:
            continue
        used.add(item['id'])
        slots[free] = dict(kind=item.get('kind', 'youtube'), id=item['id'], url=item['url'], nonce=0, auto=True,
                           channel=item['channel'], title=f"{item['channel']} — {item['title']}",
                           why=why, since=time.time())
        for key in ('image', 'video', 'every'):
            if item.get(key):
                slots[free][key] = item[key]
        if item.get('place'):
            slots[free]['place'] = item['place']  # An offered source comes with its place.
        elif where:
            slots[free]['place'] = where[0]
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
    global pending, starved
    with lock:
        topics, auto = list(state['topics']), state['auto']
        mine = [(i, slot['id']) for i, slot in enumerate(state['slots']) if slot and slot['kind'] == 'youtube']
        cameras = [(i, slot['id']) for i, slot in enumerate(state['slots'])
                   if slot and slot.get('auto') and slot['kind'] == 'camera']
        current = {item['id'] for item in offers} if time.time()-offers_at < OFFER_SECONDS else None
    for topic in topics:
        # The topic itself, plus any related phrases suggested when it ran dry (other words for the same
        # kind of event, other languages, places in the news).
        with lock:
            queries = [topic] + list(state['related'].get(topic, {}).get('queries', []))
        live, seen = [], set()
        for query in queries:
            try:
                for item in search(query):
                    if item['id'] not in seen:
                        seen.add(item['id'])
                        live.append(dict(item, topic=topic, count=viewers(item)))
            except (OSError, ValueError):
                pass  # One failed search does not empty the list; earlier finds are kept below.
        live = sorted((item for item in live if item['count'] >= 0), key=lambda item: -item['count'])
        if live or topic not in found:
            found[topic] = live  # An empty reply does not wipe earlier finds.
    for topic in set(found)-set(topics):
        del found[topic]
    if not auto:
        pending = None
        return
    checked = [(i, video, health(video)) for i, video in mine]
    ended = []
    if current is not None:
        ended += [(i, camera) for i, camera in cameras if camera not in current]  # its event has gone quiet
    with lock:
        slots = state['slots']
        for i, video, found_as in checked:
            slot = slots[i]
            if not slot or slot['id'] != video:
                continue
            if found_as == 'live' and not slot.get('live'):
                slot['live'] = True
                ended = ended or [(i, None)]  # nothing to remove; makes the new flag get saved below
            # An automatic stream leaves as soon as it is not live. One placed by hand may be an ordinary video
            # or a recording put there on purpose, so it leaves when it is unavailable, or when it was seen
            # live on the wall and has now ended.
            if found_as == 'gone':
                retire(i, 'unavailable on YouTube')
                ended = ended or [(i, None)]
            elif found_as in ('ended', 'video') and (slot.get('auto') or slot.get('live')):
                retire(i, 'no longer live')
                ended = ended or [(i, None)]
        for i, video in ended:
            if slots[i] and slots[i]['id'] == video and slots[i].get('auto'):
                slots[i] = None
                state['version'] += 1
                if state['audio'] == i:
                    state['audio'] = None
        if ended:
            save()
        waiting = bool(candidates()) and not all(slots)
        starved = not all(slots) and not candidates()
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

def visible_streams():
    """Only loaded tiles can be compared. Call with the lock held."""
    return {i: (slot['id'], slot['nonce']) for i in tiles(state['layout'])
            if (slot := state['slots'][i])}


def watch_repeats():
    """Outlets often carry the same camera feed. Compare what the tiles actually show and keep one of each.

    Once every few minutes, and shortly after a stream changes, the wall window is photographed once a second
    for two minutes. Each tile is reduced to a small brightness pattern; two tiles repeat each other when
    those patterns match closely at some time offset (restreams run seconds apart, with their own logos).
    Of a repeating set, a stream added by hand always stays; otherwise the one running furthest ahead stays,
    and the others are taken off for a couple of hours so the finder picks something different.
    """
    try:
        from array import array
        from PIL import Image
        import screen_layout as layout
        from ctypes import wintypes as w
    except ImportError:
        return  # Needs Pillow; without it the wall simply does not check.
    u, g = layout.u, layout.g
    for fn, args, result in ((u.GetWindowDC, [w.HWND], w.HDC), (u.ReleaseDC, [w.HWND, w.HDC], c.c_int),
                             (u.PrintWindow, [w.HWND, w.HDC, w.UINT], w.BOOL), (g.CreateCompatibleDC, [w.HDC], w.HDC),
                             (g.CreateCompatibleBitmap, [w.HDC, c.c_int, c.c_int], w.HBITMAP),
                             (g.SelectObject, [w.HDC, w.HGDIOBJ], w.HGDIOBJ), (g.DeleteDC, [w.HDC], w.BOOL),
                             (g.GetDIBits, [w.HDC, w.HBITMAP, w.UINT, w.UINT, c.c_void_p, c.c_void_p, w.UINT], c.c_int)):
        fn.argtypes, fn.restype = args, result

    def photograph(grey=True):
        """The wall page as a greyscale image, or None when it cannot be read right now."""
        found_window = [win for win in layout.windows() if win['title'] == 'Stream Wall']
        if len(found_window) != 1 or found_window[0]['minimized']:
            return None
        hwnd = found_window[0]['hwnd']
        outer = layout.bounds(hwnd, visible=False)
        page = layout.bounds(hwnd)
        try:  # The layout entry is the page area exactly.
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
        image = image.crop((page[0]-outer[0], page[1]-outer[1], page[2]-outer[0], page[3]-outer[1]))
        return image.convert('L') if grey else image

    global capture
    capture = photograph  # also used to hand the picker a picture of one tile

    def showing():
        with lock:
            return state['layout'], visible_streams()

    last_round, seen = 0.0, None
    while True:
        time.sleep(5)
        layout_name, before = showing()
        if covered:
            seen = None  # Unloaded players show nothing; start over, with time to settle, once the cover lifts.
            continue
        if before != seen:
            seen, changed_at = before, time.time()
        # Streams need a moment to start playing before they can be compared.
        settled = time.time()-changed_at >= WATCH_SETTLE
        due = settled and (time.time()-last_round >= WATCH_EVERY or changed_at > last_round)
        if not due or len(before) < 2 or time.time()-panel_open < 10:
            continue
        rects, started = tiles(layout_name), time.time()
        order = [i for i in rects if i in before]
        patterns = array('f')  # sample by sample, tile by tile: 13 rows of 23 brightness values each
        usable = True
        for n in range(WATCH_SAMPLES):
            if covered or time.time()-panel_open < 10 or showing() != (layout_name, before):
                usable = False  # Covered, closed or changed mid-way: try again later.
                break
            image = photograph()
            if image is None:
                usable = False
                break
            for k, i in enumerate(order):
                left, top, right, bottom = rects[i]
                tile = image.crop((int(left*image.width), int(top*image.height), int(right*image.width), int(bottom*image.height)))
                small = tile.resize((64, 36), Image.BILINEAR).tobytes()
                for upper in range(5*64+9, 31*64+9, 128):  # rows 5-30, columns 9-54, the centre: no logos or tickers
                    lower = upper+64
                    patterns.extend((small[at]+small[at+1]+small[at+64]+small[at+65])/4
                                    for at in range(upper, lower-18, 2))  # each value: the mean of 2 x 2 pixels
            image.close()  # Release the full-resolution capture before the sampling sleep.
            time.sleep(max(0, started+n+1-time.time()))
        last_round = time.time()
        if not usable:
            last_round -= WATCH_EVERY-60
            continue
        # A tile whose picture never changes in two minutes is not showing a stream: an "offline" or
        # "ended" card, or a player that stopped.
        # The comparing needs numpy, which is several times the size of everything else here. It is done by a
        # program that lives for that second only (deskkit/repeatscan.py), so the wall never holds numpy itself.
        try:
            ask = dict(samples=WATCH_SAMPLES, tiles=len(order), max_lag=WATCH_MAX_LAG, still_change=STILL_CHANGE,
                       repeat_score=REPEAT_SCORE)
            done = subprocess.run([sys.executable, str(BASE / 'deskkit' / 'repeatscan.py')], capture_output=True,
                                  input=json.dumps(ask).encode()+b'\n'+patterns.tobytes(), timeout=120,
                                  creationflags=0x08000000)  # no console window
            found = json.loads(done.stdout)
        except (OSError, ValueError, subprocess.SubprocessError):
            continue  # No numpy, or it failed: nothing is taken off the wall on a guess.
        del patterns
        frozen = {order[k] for k in found['frozen']}
        group = {i: i for i in order}  # union-find over slots
        delay = {i: 0 for i in order}  # seconds behind the first member of its set
        def root(i):
            while group[i] != i:
                i = group[i]
            return i
        for a, b, best_lag in found['links']:  # pairs showing the same pictures, best_lag seconds apart
            if root(order[a]) != root(order[b]):
                delay[order[b]] = delay[order[a]]-best_lag  # positive lag: a runs behind b
            group[root(order[b])] = root(order[a])
        with lock:
            slots, dropped = state['slots'], False
            for i in frozen:
                # A camera that sends a new picture every minute or so is not a frozen stream.
                if slots[i] and slots[i].get('auto') and slots[i]['kind'] != 'camera' and (slots[i]['id'], slots[i]['nonce']) == before[i]:
                    stalled[slots[i]['id']] = time.time()+STILL_MINUTES*60
                    slots[i], dropped = None, True
                    if state['audio'] == i:
                        state['audio'] = None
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
    # page: changes when wall.html is edited, which tells the open wall to load the new one.
    return dict(state, dashboards=DASHBOARDS, ai=time.time()-picker_seen < PICKER_ALIVE, choosing=bool(pending), covered=covered,
                page=max((PAGES / name).stat().st_mtime_ns for name in ('wall.html', 'live-player.js')),
                repeats=sum(1 for until, _ in list(repeats.values()) if until > time.time()))

def note(text):
    try:
        with EVENTS.open('a', encoding='utf-8') as log:
            log.write(time.strftime('%Y-%m-%d %H:%M:%S ')+text+'\n')
    except OSError:
        pass

def watch_cover():
    """Follow the black-out keys (MessengerDock/MonitorPrivacy.exe). While its cover is over the wall (Home, or
    Page Down for every monitor) nobody can see the streams, so the wall page unloads every player: no decoding, no
    downloading. It loads them again, at the live edge, when the cover lifts. The helper writes its cover state
    to MonitorPrivacy.status on every key press; a helper that is not running covers nothing."""
    global covered
    while True:
        time.sleep(.25)
        now = win.cover_on('Stream Wall')
        if now is None:
            continue  # The file is being written this instant.
        if now != covered:
            covered = now
            note('cover on: wall page told to unload its players' if now else 'cover off: wall page told to load its players again')

def save():
    # Feeds taken off as repeats are remembered across restarts too.
    store.save_json(STATE, dict(state, repeats=repeats))

def show_wall():
    """The wall as a borderless window of its own (WebView2 through pywebview). A browser app window keeps
    drawing its title bar and frame even where they are clipped away; this one has neither, so the tiles sit
    flush against the neighbouring panels and the window can be kept always on top. Runs until it closes."""
    # Streams must start playing by themselves, muted or not, without a click. The browser is shared with the
    # market wall and its site window (wallwindow.shared_browser), so its arguments are theirs too.
    browser = wallwindow.shared_browser()
    import webview
    window = webview.create_window(registry.TITLES['stream_wall'], f'http://localhost:{PORT}/wall', frameless=True, easy_drag=False,
                                   x=5760, y=0, width=1280, height=1440, background_color='#000000')
    def until_stopped():
        while not STOP.exists():
            time.sleep(1)
            wallwindow.fill(window)  # the page is sometimes left smaller than its window at a start
        window.destroy()
    # The layout lock (screen_layout.py watch) moves this window into its saved tile.
    webview.start(until_stopped, **browser)

def act(request):
    """Apply one change from the control page."""
    do = request.get('do')
    slot = request.get('slot')
    if do == 'playback':
        mode, quality = request.get('mode'), request.get('quality')
        if mode not in ('efficient', 'original') or quality not in streammedia.HEIGHTS:
            raise ValueError('Unknown playback setting.')
        with lock:
            state.update(playback=mode, quality=quality, version=state['version'] + 1)
            save()
        return
    if do in ('set', 'clear', 'reload', 'swap', 'audio', 'dead') and slot is not None \
            and not (isinstance(slot, int) and 0 <= slot < SLOTS):
        raise ValueError('Unknown slot.')
    if do == 'open':
        return  # The wall window lives and dies with this program; nothing to open.
    if do == 'dead':
        # The wall page saw a player fail: YouTube's "Video unavailable" card, a stream that ended, or a player
        # that never started playing while its neighbours did.
        video, why = str(request.get('id', '')), request.get('why')
        if not isinstance(slot, int) or why not in ('unavailable', 'ended', 'stuck'):
            raise ValueError('Unknown report.')
        found_as = health(video) if why == 'ended' and re.fullmatch(r'[\w-]{11}', video) else None  # may use the network
        with lock:
            now, current = time.time(), state['slots'][slot]
            if covered or not current or current['id'] != video or current['kind'] != 'youtube':
                return
            if why == 'ended' and found_as == 'live':
                current['nonce'] += 1  # Still live after all (a break in the broadcast): load the player again.
                state['version'] += 1
                note(f'slot {slot+1} reloaded (player stopped but the stream is live): {video}')
            elif why == 'stuck' and len([at for at in stuck_times if now-at < STUCK_WINDOW]) >= STUCK_LIMIT:
                return  # Many players stuck at once is a problem here, not with the streams.
            else:
                if why == 'stuck':
                    stuck_times[:] = [at for at in stuck_times if now-at < STUCK_WINDOW]+[now]
                retire(slot, dict(unavailable='player says unavailable', ended='player says ended',
                                  stuck='player never started playing')[why])
            save()
        wake.set()  # Find a replacement right away.
        return
    if do == 'places':
        # Where each stream is from, worked out by the picker from its title and channel.
        named = request.get('places')
        with lock:
            for slot in state['slots']:
                if slot and isinstance(named, dict) and slot['id'] in named and not slot.get('place'):
                    slot['place'] = str(named[slot['id']])[:60].strip()
                    slot['place_tries'] = slot.get('place_tries', 0)+1
            state['version'] += 1
            save()
        return
    if do == 'offer':
        global offers, offers_at, camera_limit
        clean = []
        for item in (request.get('items') or [])[:20]:
            if not isinstance(item, dict):
                continue
            kind, ident = item.get('kind'), str(item.get('id', ''))[:120]
            if kind == 'youtube' and re.fullmatch(r'[\w-]{11}', ident):
                url = 'https://www.youtube.com/watch?v='+ident
            elif kind == 'camera' and ident and re.match(r'https?://', str(item.get('image', ''))):
                url = str(item['image'])[:500]
            else:
                continue
            entry = dict(kind=kind, id=ident, url=url, title=str(item.get('title', ''))[:200],
                         channel=str(item.get('channel', ''))[:80], viewers='', count=0, topic='near events', offered=True,
                         place=str(item.get('place', ''))[:60].strip(), why=str(item.get('why', ''))[:160])
            if kind == 'camera':
                entry['image'] = url
                if re.match(r'https?://', str(item.get('video', ''))):
                    entry['video'] = str(item['video'])[:500]
                try:
                    entry['every'] = max(3, min(600, int(item.get('every') or 60)))
                except (TypeError, ValueError):
                    entry['every'] = 60
            clean.append(entry)
        with lock:
            changed = [entry['id'] for entry in clean] != [entry['id'] for entry in offers]
            offers, offers_at = clean, time.time()
            limit = request.get('cameras')
            if isinstance(limit, int) and 0 <= limit <= SLOTS:
                camera_limit = limit
        if changed:
            wake.set()  # Use a new source, or let go of one that is no longer offered, right away.
        return
    if do == 'related':
        suggested = request.get('queries')
        with lock:
            for topic, queries in (suggested.items() if isinstance(suggested, dict) else []):
                if topic in state['topics'] and isinstance(queries, list):
                    clean = [re.sub(r'[^\w \-]', '', str(query), flags=re.UNICODE).strip()[:60] for query in queries]
                    state['related'][topic] = dict(queries=[query for query in dict.fromkeys(clean) if query][:6], at=time.time())
            save()
        wake.set()  # Search the new phrases right away.
        return
    if do == 'pick':
        global pending
        with lock:
            # Only streams from the list that was offered can be chosen.
            offered = {item['id']: item for item in candidates()}
            picks = [(offered[pick['id']], str(pick.get('why', ''))[:160], str(pick.get('where', ''))[:60].strip())
                     for pick in request.get('picks', [])[:SLOTS]
                     if isinstance(pick, dict) and pick.get('id') in offered]
            pending = None
            fill(picks)
        return
    if do == 'set' and isinstance(request.get('camera'), dict):
        # A public camera chosen by hand from NewsMap's list.
        camera = request['camera']
        image = str(camera.get('image', ''))[:500]
        if not camera.get('id') or not re.match(r'https?://', image):
            raise ValueError('That camera has no picture.')
        resolved = dict(kind='camera', id=str(camera['id'])[:120], url=image, image=image,
                        title=str(camera.get('title', ''))[:200] or 'Camera', place=str(camera.get('place', ''))[:60].strip())
        if re.match(r'https?://', str(camera.get('video', ''))):
            resolved['video'] = str(camera['video'])[:500]
        try:
            resolved['every'] = max(3, min(600, int(camera.get('every') or 60)))
        except (TypeError, ValueError):
            resolved['every'] = 60
        request = dict(request, channel=str(camera.get('channel', '')))
    elif do == 'set':
        resolved = resolve(str(request.get('url', '')), str(request.get('title', ''))[:200])  # may use the network
    with lock:
        slots = state['slots']
        if do == 'set':
            dismiss(slots[slot])
            slots[slot] = dict(resolved, nonce=0, auto=False, channel=str(request.get('channel', ''))[:200], since=time.time())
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
        elif do == 'block':
            phrase = ' '.join(str(request.get('phrase', '')).split())[:80]
            if len(phrase) < 3:
                raise ValueError('Give at least three characters of a channel name or title.')
            if phrase.lower() not in [entry.lower() for entry in state['blocked']]:
                state['blocked'] = (state['blocked']+[phrase])[-100:]
            for i, old in enumerate(slots):  # anything matching leaves the wall now
                if old and is_blocked(old.get('channel', ''), old['title']):
                    slots[i] = None
                    if state['audio'] == i:
                        state['audio'] = None
        elif do == 'unblock':
            state['blocked'] = [entry for entry in state['blocked'] if entry != request.get('phrase')]
        elif do == 'auto':
            state['auto'] = bool(request.get('on'))
        elif do == 'topics':
            topics = [str(topic).strip()[:80] for topic in request.get('topics', []) if str(topic).strip()]
            state['topics'] = list(dict.fromkeys(topics))[:8]
            state['related'] = {topic: entry for topic, entry in state['related'].items() if topic in state['topics']}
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
            state['sound_seq'] = state.get('sound_seq', 0)+1
        elif do == 'layout' and request.get('layout') in ('grid', 'focus'):
            state['layout'] = request['layout']
        state['version'] += 1
        save()
    if do in ('clear', 'clear_all', 'auto', 'topics', 'block', 'unblock'):
        wake.set()  # Refill or re-search right away.

class Handler(LocalHandler):
    port, pages = PORT, PAGES
    # Keep-alive: the wall's players ask for a playlist or segment several times a second. Every answer carries a
    # Content-Length (reply(), and the media proxy closes the connection when it has none to pass on). An idle
    # connection is closed after the timeout, so a page left open does not hold a server thread for ever.
    protocol_version = 'HTTP/1.1'
    timeout = 30

    def do_GET(self):
        global players, player_status
        if not self.trusted():
            return self.reply(403, dict(error='Forbidden'))
        url = urllib.parse.urlparse(self.path)
        try:
            if self.serve_page(url.path):
                return
            if url.path == '/api/live':
                query = urllib.parse.parse_qs(url.query)
                video, height = query.get('video', [''])[0], int(query.get('height', ['480'])[0])
                with lock:
                    visible = {slot['id'] for i, slot in enumerate(state['slots'])
                               if slot and slot['kind'] == 'youtube' and i in tiles(state['layout'])}
                    if covered or video not in visible or state['playback'] != 'efficient':
                        return self.reply(404, dict(error='That stream is not playing.'))
                if query.get('renew') == ['1']:
                    streammedia.invalidate(video)
                manifest = streammedia.master(video, height)
                return self.reply(200, manifest.encode(), 'application/vnd.apple.mpegurl')
            if url.path == '/api/media':
                return streammedia.proxy(self, urllib.parse.parse_qs(url.query))
            if url.path == '/api/player-status':
                return self.reply(200, dict(players=player_status))
            if url.path == '/api/state':
                query = urllib.parse.parse_qs(url.query)
                loaded = query.get('players', [''])[0]
                if loaded.isdigit() and int(loaded) != players:  # sent by the wall page only
                    players = int(loaded)
                    note(f'wall page has {players} player(s) loaded')
                status = query.get('status', [''])[0]
                if status and len(status) < 4096:
                    snapshot = json.loads(status)
                    if isinstance(snapshot, list) and len(snapshot) <= SLOTS:
                        player_status = snapshot
                reloading = query.get('reloading', [''])[0]
                if reloading:
                    note('wall page reloads itself: ' + reloading[:120])
                if 'panel=1' in url.query:
                    global panel_open
                    panel_open = time.time()  # The wall's picker panel is covering tiles right now.
                with lock:
                    return self.reply(200, public_state())
            if url.path == '/api/found':
                merged = sorted((dict(item, match=matches_topic(item)) for items in list(found.values()) for item in items
                                 if not is_blocked(item['channel'], item['title'])),
                                key=lambda item: (not item['match'], -item['count']))
                return self.reply(200, dict(results=merged[:40]))
            if url.path == '/api/frame':
                # One tile as a small picture, for the picker to read on-screen captions and judge the scene.
                number = urllib.parse.parse_qs(url.query).get('slot', [''])[0]
                image = capture(grey=False) if capture and not covered and number.isdigit() and int(number) < SLOTS else None
                if image is None:
                    return self.reply(503, dict(error='No picture available'))
                with lock:
                    left, top, right, bottom = tiles(state['layout']).get(int(number), (0, 0, 0, 0))
                if right <= left:
                    return self.reply(404, dict(error='That slot is not shown'))
                tile = image.crop((int(left*image.width), int(top*image.height), int(right*image.width), int(bottom*image.height)))
                tile.thumbnail((640, 360))
                import io
                buffer = io.BytesIO()
                tile.save(buffer, 'JPEG', quality=80)
                return self.reply(200, buffer.getvalue(), 'image/jpeg')
            if url.path == '/api/pending':
                # Asked by the AI picker; the question itself tells the wall a picker is running.
                global picker_seen
                picker_seen = time.time()
                with lock:
                    wanted = [slot['id'] for _, slot in unlocated()]
                about = {video: describe(video) for video in wanted}  # may fetch; not under the lock
                with lock:
                    need = sum(1 for slot in state['slots'] if not slot) if pending else 0
                    return self.reply(200, dict(
                        need=need, topics=state['topics'],
                        current=[dict(title=slot['title'], channel=slot.get('channel', '')) for slot in state['slots'] if slot],
                        # Streams taken off because their picture matched a tile that is still on the wall.
                        repeated=[title for _, title in list(repeats.values())[-12:]],
                        # Streams on the wall whose location has not been worked out yet.
                        unlabeled=[dict(id=slot['id'], slot=i, title=slot['title'], description=about.get(slot['id'], ''))
                                   for i, slot in unlocated()],
                        # Topics that have run out of streams to show and have no fresh related phrases.
                        need_queries=[topic for topic in state['topics'] if starved and state['auto'] and
                                      time.time()-state['related'].get(topic, {}).get('at', 0) > RELATED_HOURS*3600],
                        candidates=[{key: item[key] for key in ('id', 'title', 'channel', 'viewers', 'topic')}
                                    for item in candidates()[:40]] if need else []))
            if url.path == '/api/cams':
                place = urllib.parse.parse_qs(url.query).get('q', [''])[0].strip()[:60]
                return self.reply(200, dict(results=cams(place)))
            if url.path == '/api/search':
                query = urllib.parse.parse_qs(url.query).get('q', [''])[0].strip()
                return self.reply(200, dict(results=search(query) if query else []))
            self.reply(404, dict(error='Not found'))
        except (OSError, ValueError) as error:
            self.reply(502, dict(error=str(error)))

    def do_POST(self):
        if not self.trusted() or self.path != '/api/action':
            self.close_connection = True  # its body is not read, so the connection cannot carry another request
            return self.reply(403, dict(error='Forbidden'))
        try:
            act(self.body())
            with lock:
                self.reply(200, public_state())
        except (OSError, ValueError, TypeError) as error:
            self.reply(400, dict(error=str(error)))

def guarded(work):
    try:
        work()
    except Exception:
        app.record_crash(LOG)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stop', action='store_true')
    parser.add_argument('--no-wall', action='store_true', help='Serve the pages without opening the wall window')
    args = parser.parse_args()
    if args.stop:
        STOP.touch()
        return
    if not app.single_instance(registry.MUTEX['stream_wall']):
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
        for slot in state['slots']:
            if slot and not slot.get('place'):
                # Unplaced streams get a fresh look once they have had time to start playing.
                slot.update(since=time.time(), place_tries=0)
        server = ThreadingHTTPServer(('127.0.0.1', PORT), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        threading.Thread(target=auto_loop, daemon=True).start()
        threading.Thread(target=guarded, args=(watch_repeats,), daemon=True).start()
        threading.Thread(target=guarded, args=(watch_cover,), daemon=True).start()
        if args.no_wall:
            while not STOP.exists():
                time.sleep(1)
        else:
            show_wall()
            STOP.touch()  # Closing the window ends the program too.
        server.shutdown()
    except Exception:
        app.record_crash(LOG)
        raise

if __name__ == '__main__':
    main()
