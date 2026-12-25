"""Strip along the bottom of the left monitor: the weather from Nova's morning brief at the left end, Claude's
weekly limits at the right end ("right": "today" in market-ticker.json puts today's calendar back there), Nova's
mic beside them (click it to switch her listening on or off), and hardware figures (CPU, GPU, VRAM, RAM, disk, network) in the middle, or, with "middle": "prices", the
scrolling price tape. The prices and weather need no account or API key; the Claude limits read Claude
Code's own sign-in."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from collections import deque
import ctypes as c
from ctypes import wintypes as w
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import urllib.request

from deskkit import nova, registry

BASE = Path(__file__).resolve().parent
CONFIG = BASE / 'market-ticker.json'
STOP = BASE / 'market-ticker.stop'
STATE = BASE / 'market-ticker-state.json'
CLAUDE_LIMITS = BASE / 'claude-limits.json'    # what the Claude tile shows, for the Stream Deck
NOVA = f"http://127.0.0.1:{registry.PORTS['nova']}"
# Nova's /api wants her local key, which she writes anew at each start (waifu/app/local_token.py).
NOVA_TOKEN_FILE = Path(os.environ.get('LOCALAPPDATA', '')) / 'waifu' / 'nova-local.token'

MIC_SETTLE = 1.5  # seconds after her microphone is switched in which her server may still say the old state

def nova_headers():
    try:
        token = NOVA_TOKEN_FILE.read_text(encoding='utf-8-sig').strip()
    except OSError:
        token = ''
    return {'X-Nova-Token': token} if token else {}
WEATHER_WIDTH, TODAY_WIDTH, CLAUDE_WIDTH, MIC_WIDTH = 660, 600, 220, 52
NOW_WIDTH = 410    # the current-weather tile inside WEATHER_WIDTH; the hours take the rest
# NewsMap's palette (public/style.css): --text, --muted, --border, --accent, --bg, --surface, --text-2.
TEXT, DIM, LINE, ACCENT, BACK = '#ece8e1', '#8a847a', '#3a3834', '#d97757', '#1b1a18'
SURFACE, TEXT_2 = '#22211e', '#b8b2a8'
WARN, BAD, RAIN = '#d9a657', '#e06c6c', '#6b9ce3'
GREEN = '#7fbf8f'
GAP, INSET = 6, 6    # between tiles, and above and below them

PAIRS = (('RAM', 'VRAM'), ('DOWN', 'UP'))    # figures that share one tile, a row each
ARROWS = {'DOWN': '↓', 'UP': '↑'}

def stat_tiles(modules, disks=False):
    """hwstats modules grouped into the strip's tiles: a list of one or two modules per tile.
    Disk free space is left out unless asked for."""
    rows = {module[0]: module for module in modules if disks or not module[0].endswith(' FREE')}
    tiles, used = [], set()
    for label in rows:
        if label not in used:
            group = next((pair for pair in PAIRS if label in pair), (label,))
            used.update(group)
            tiles.append([rows[member] for member in group if member in rows])
    return tiles

def celsius(fahrenheit):
    """Nova's brief gives °F; the strip shows °C beside it."""
    return round((fahrenheit - 32) * 5 / 9)

def remaining(used):
    """Percent of a limit still left, given the percent used."""
    return max(0, min(100, 100 - round(used)))

def icon_kind(code):
    """A WMO weather code (what Nova's brief carries) as one of the strip's drawn icons, or None."""
    if not isinstance(code, int):
        return None
    if code in (0, 1):
        return 'clear'
    if code == 2:
        return 'partly'
    if code == 3:
        return 'cloud'
    if code in (45, 48):
        return 'fog'
    if code in (71, 73, 75, 77, 85, 86):
        return 'snow'
    if code in (95, 96, 99):
        return 'storm'
    if 51 <= code <= 67 or 80 <= code <= 82:
        return 'rain'
    return None

def weather_icon(code, day, size):
    """A flat weather icon in the strip's colours as a PIL image (a moon instead of a sun at night),
    or None for a code it has no drawing for."""
    from PIL import Image, ImageDraw
    kind = icon_kind(code)
    if not kind:
        return None
    s = size * 4
    image = Image.new('RGBA', (s, s))
    draw = ImageDraw.Draw(image)
    clear = (0, 0, 0, 0)

    def disc(x, y, r, fill):
        draw.ellipse(((x - r) * s, (y - r) * s, (x + r) * s, (y + r) * s), fill=fill)

    def stroke(x0, y0, x1, y1, width, fill):
        draw.line((x0 * s, y0 * s, x1 * s, y1 * s), fill=fill, width=round(width * s))
        disc(x0, y0, width / 2, fill)
        disc(x1, y1, width / 2, fill)

    def light(x, y, r):
        if day:
            disc(x, y, r * .52, ACCENT)
            for i in range(8):
                dx, dy = math.cos(i * math.pi / 4), math.sin(i * math.pi / 4)
                stroke(x + dx * r * .76, y + dy * r * .76, x + dx * r, y + dy * r, r * .17, ACCENT)
        else:
            disc(x, y, r * .8, TEXT)
            disc(x + r * .36, y - r * .28, r * .68, clear)

    def cloud(x, y, width, fill=TEXT_2):
        """Left edge, bottom edge, width; it stands about two thirds of its width tall."""
        height = width * .34
        draw.rounded_rectangle((x * s, (y - height) * s, (x + width) * s, y * s), radius=height * s / 2, fill=fill)
        disc(x + width * .34, y - height * .95, width * .2, fill)
        disc(x + width * .6, y - height * 1.15, width * .27, fill)

    if kind == 'clear':
        light(.5, .5, .46)
    elif kind == 'partly':
        light(.36, .36, .32)
        cloud(.17, .87, .78, clear)    # a gap between the cloud and the sun behind it
        cloud(.2, .84, .72)
    elif kind == 'cloud':
        cloud(.08, .78, .84)
    else:
        cloud(.1, .62, .8)
        if kind == 'rain':
            for x in (.34, .54, .74):
                stroke(x, .75, x - .06, .9, .07, RAIN)
        elif kind == 'snow':
            for x, y in ((.3, .78), (.5, .9), (.7, .78)):
                disc(x, y, .055, TEXT)
        elif kind == 'storm':
            bolt = ((.56, .56), (.38, .8), (.5, .8), (.43, .99), (.67, .72), (.54, .72))
            draw.polygon([(x * s, y * s) for x, y in bolt], fill=WARN)
        else:
            stroke(.16, .76, .84, .76, .07, DIM)
            stroke(.3, .9, .7, .9, .07, DIM)
    return image.resize((size, size), Image.LANCZOS)

def mic_look(state):
    """What Nova's GET /api/mic answer (None when she is down) looks like on the strip:
    'down', 'off' (no page has the mic on, or none is open), 'listening' or 'hearing' (you are mid-sentence)."""
    if not state:
        return 'down'
    if state.get('hearing'):
        return 'hearing'
    return 'listening' if state.get('listening') else 'off'

def mic_icon(look, size):
    """A flat microphone in the strip's colours as a PIL image: struck through and dim when she isn't
    listening, the accent while she listens, green with sound waves while she hears you, faint when she is down."""
    from PIL import Image, ImageDraw
    color = {'down': LINE, 'off': DIM, 'listening': ACCENT, 'hearing': GREEN}[look]
    s = size * 4
    image = Image.new('RGBA', (s, s))
    draw = ImageDraw.Draw(image)
    line = round(s * .075)
    draw.rounded_rectangle((s * .38, s * .1, s * .62, s * .58), radius=s * .12, fill=color)
    draw.arc((s * .26, s * .26, s * .74, s * .7), 0, 180, fill=color, width=line)
    draw.line((s * .5, s * .7, s * .5, s * .84), fill=color, width=line)
    draw.line((s * .36, s * .86, s * .64, s * .86), fill=color, width=line)
    if look == 'off':
        gap = round(s * .07)    # a gap either side of the stroke, so it reads over the glyph
        draw.line((s * .2, s * .14, s * .8, s * .86), fill=(0, 0, 0, 0), width=line + gap * 2)
        draw.line((s * .2, s * .14, s * .8, s * .86), fill=color, width=line)
    elif look == 'hearing':
        for r in (.36, .48):
            box = (s * (.5 - r), s * (.36 - r), s * (.5 + r), s * (.36 + r))
            draw.arc(box, -35, 35, fill=color, width=line)
            draw.arc(box, 145, 215, fill=color, width=line)
    return image.resize((size, size), Image.LANCZOS)

def fetch_brief():
    """The weather and today sections of Nova's brief. Plain reads leave 'since last brief' alone, and
    Nova keeps the brief cached for five minutes, so polling costs her nothing."""
    request = urllib.request.Request(NOVA + '/api/brief', headers={'User-Agent': 'Pepsi ticker', **nova_headers()})
    with urllib.request.urlopen(request, timeout=90) as response:
        brief = json.load(response)
    sections = brief.get('sections') or {}
    return dict(generated=brief.get('generated', 0), weather=sections.get('weather') or {},
                today=sections.get('today') or {})

def clock_today(text):
    """'3:00 PM' as a timestamp today, or None."""
    try:
        clock = time.strptime(text.strip(), '%I:%M %p')
    except (ValueError, AttributeError):
        return None
    now = time.localtime()
    return time.mktime((now.tm_year, now.tm_mon, now.tm_mday, clock.tm_hour, clock.tm_min, 0, 0, 0, -1))

def bmp(text):
    """Tk 8.6 cannot draw characters outside the basic plane; drop them from titles."""
    return ''.join(ch for ch in str(text) if ord(ch) < 0x10000 and ch != '\ufe0f').strip()

def today_items(today, now=None):
    """Today's holidays, events still to come, reminders and anime episodes as
    (sort key, icon, label, text, colour), then the next days' items if today is light."""
    now = now or time.time()
    items = []
    for holiday in today.get('holidays') or []:
        items.append((0, holiday.get('icon') or '', 'Today', holiday.get('name', ''), TEXT))
    for event in today.get('events') or []:
        span = event.get('time') or ''
        if 'all day' in span.lower():
            items.append((1, '', 'All day', event.get('title', ''), TEXT))
            continue
        start, _, end = span.partition(' to ')
        ends = clock_today(end)
        if ends and ends < now:
            continue
        starts = clock_today(start)
        current = bool(starts and starts <= now)
        items.append((starts or event.get('at') or 2, '', 'Now' if current else start.strip(),
                      event.get('title', ''), ACCENT if current else TEXT))
    for reminder in today.get('reminders') or []:
        flagged = reminder.get('late') or reminder.get('important')
        items.append((reminder.get('at') or 2, '', reminder.get('time', ''), reminder.get('text', ''),
                      ACCENT if flagged else TEXT))
    for show in today.get('anime') or []:
        at = clock_today(show.get('time', ''))
        if at and at < now - 1800:
            continue
        episode = f" ep {show['episode']}" if show.get('episode') else ''
        items.append((at or 2, '', show.get('time', ''), f"{show.get('title', '')}{episode}", TEXT))
    items.sort(key=lambda item: item[0])
    if len(items) < 2:
        for coming in today.get('upcoming') or []:
            label = f"{coming.get('day', '')} {coming.get('time', '')}".strip()
            items.append((coming.get('at') or 9e12, coming.get('icon') or '', label, coming.get('title', ''), DIM))
            if len(items) >= 4:
                break
    return items

def fetch_quote(symbol, kind):
    if kind == 'crypto':
        url = f'https://api.exchange.coinbase.com/products/{symbol}-USD/stats'
    else:
        url = f'https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?interval=1m&range=1d'
    request = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(request, timeout=10) as response:
        value = json.load(response)
    now = time.time()
    if kind == 'crypto':
        price, previous = float(value['last']), float(value['open'])
        quote_time, session = now, '24H'
    else:
        meta = value['chart']['result'][0]['meta']
        price = float(meta['regularMarketPrice'])
        previous = float(meta.get('previousClose', meta['chartPreviousClose']))
        quote_time = float(meta['regularMarketTime'])
        regular = meta.get('currentTradingPeriod', {}).get('regular', {})
        session = 'SESSION' if regular.get('start', 0) <= now < regular.get('end', 0) else 'CLOSE'
    if not all(math.isfinite(x) and x > 0 for x in (price, previous)):
        raise ValueError('Invalid quote')
    return dict(symbol=symbol, kind=kind, price=price, change=(price/previous-1)*100,
                quote_time=quote_time, fetched=now, session=session)

def taskbars(monitor):
    import screen_layout as layout
    found = []
    @layout.WINDOWPROC
    def visit(hwnd, unused):
        name = c.create_unicode_buffer(256)
        layout.u.GetClassNameW(hwnd, name, 256)
        if name.value in ('Shell_TrayWnd', 'Shell_SecondaryTrayWnd'):
            rect = layout.bounds(hwnd, visible=False)
            if layout.inside_monitor({'bounds': rect}, {'rect': monitor}):
                found.append(hwnd)
        return True
    layout.u.EnumWindows(visit, 0)
    return found

def watchdog(pid, monitor):
    import screen_layout as layout
    layout.bind(layout.k, 'WaitForSingleObject', [w.HANDLE, w.DWORD], w.DWORD)
    handle = layout.k.OpenProcess(0x100000, False, pid)
    if handle:
        layout.k.WaitForSingleObject(handle, 0xffffffff)
        layout.k.CloseHandle(handle)
    for hwnd in taskbars(monitor):
        layout.u.ShowWindowAsync(hwnd, 8)

class Ticker:
    def __init__(self):
        import screen_layout as layout
        import tkinter as tk
        import tkinter.font as fonts
        self.layout, self.tk = layout, tk
        self.config = json.loads(CONFIG.read_text())
        self.monitor = layout.monitors()[0]
        self.rect = self.monitor['rect']
        self.height = self.rect[3] - self.monitor['work'][3]
        if self.height < 32 or self.height > 140:
            self.height = 72
        self.lock, self.quotes, self.errors = threading.Lock(), {}, {}
        self.shutdown = threading.Event()
        self.root = tk.Tk()
        self.root.title('Left Monitor Market Ticker')
        self.root.overrideredirect(True)
        self.root.attributes('-topmost', True)
        self.width = self.rect[2] - self.rect[0]
        self.root.geometry(f'{self.width}x{self.height}+0+0')
        self.root.configure(bg='#1b1a18')
        self.canvas = tk.Canvas(self.root, bg='#1b1a18', highlightthickness=0)
        self.canvas.pack(fill='both', expand=True)
        self.price_font = fonts.Font(family='Consolas', size=-24, weight='bold')
        self.symbol_font = fonts.Font(family='Segoe UI', size=-21, weight='bold')
        self.small_font = fonts.Font(family='Segoe UI', size=-12)
        self.change_font = fonts.Font(family='Consolas', size=-16)
        self.history = {}
        self.brief, self.brief_error = None, None
        self.use_brief = self.config.get('brief', True)
        self.left = WEATHER_WIDTH if self.use_brief else 0
        # The right end: Claude's weekly limits (default), or today's calendar from the brief.
        self.right_mode = self.config.get('right', 'claude')
        if self.right_mode == 'claude':
            right_width = CLAUDE_WIDTH
        else:
            right_width = TODAY_WIDTH if self.use_brief else 0
            self.right_mode = 'today' if self.use_brief else None
        self.right = self.width - right_width
        # Nova's mic, just left of the right end; the middle stops at middle_end.
        self.use_mic = self.config.get('mic', True)
        self.middle_end = self.right - MIC_WIDTH - GAP if self.use_mic else self.right
        self.mic_state, self.mic_wake = None, threading.Event()
        self.mic_told, self.mic_drawn = 0., None  # when her microphone was last said to be switched, and the look on screen
        self.claude, self.claude_error = None, None
        self.temp_font = fonts.Font(family='Segoe UI', size=-30, weight='bold')
        self.metric_font = fonts.Font(family='Segoe UI', size=-22, weight='bold')
        self.sky_font = fonts.Font(family='Segoe UI', size=-15, weight='bold')
        self.detail_font = fonts.Font(family='Segoe UI', size=-13)
        self.hour_font = fonts.Font(family='Consolas', size=-14, weight='bold')
        self.title_font = fonts.Font(family='Segoe UI', size=-17)
        self.label_font = fonts.Font(family='Consolas', size=-14, weight='bold')
        self.emoji_cache, self.tile_cache = {}, {}
        # The middle of the strip: hardware figures (default) or the scrolling price tape.
        self.prices = self.config.get('middle', 'stats') == 'prices'
        if not self.prices:
            from deskkit import hwstats
            self.hardware = hwstats.HardwareStats()
            self.stat_label_font = fonts.Font(family='Segoe UI', size=-11, weight='bold')
            self.stat_value_font = fonts.Font(family='Consolas', size=-17, weight='bold')
        self.make_artwork()
        self.position, self.last_tick, self.paused = 0., time.perf_counter(), False
        self.hovered = False
        self.menu = tk.Menu(self.root, tearoff=False)
        if self.prices:
            self.menu.add_command(label='Pause / resume scrolling', command=self.pause)
            self.menu.add_command(label='Refresh prices now', command=self.refresh)
        self.menu.add_separator()
        self.menu.add_command(label='Close strip and restore taskbar', command=self.close)
        self.canvas.bind('<Button-3>', lambda e: self.menu.tk_popup(e.x_root, e.y_root))
        self.canvas.bind('<Button-1>', self.click)
        self.canvas.bind('<Enter>', lambda e: setattr(self, 'hovered', True))
        self.canvas.bind('<Leave>', lambda e: setattr(self, 'hovered', False))
        self.root.bind('<Escape>', lambda e: self.close())
        self.root.protocol('WM_DELETE_WINDOW', self.close)
        self.root.update_idletasks()
        layout.bind(layout.u, 'GetParent', [w.HWND], w.HWND)
        self.hwnd = layout.u.GetParent(self.root.winfo_id())
        if not self.hwnd:
            self.hwnd = self.root.winfo_id()
        # Position in physical pixels after Tk creates its native wrapper.
        layout.u.SetWindowPos(self.hwnd, w.HWND(-1), self.rect[0], self.rect[3]-self.height,
                              self.width, self.height, 0x0010)
        self.original_taskbars = taskbars(self.rect)
        subprocess.Popen([sys.executable, str(Path(__file__)), '--watch-parent', str(__import__('os').getpid()),
                          '--monitor='+','.join(map(str, self.rect))], creationflags=0x08000000)
        self.hide_taskbar()
        if self.prices:
            threading.Thread(target=self.poll, daemon=True).start()
        if self.use_brief:
            threading.Thread(target=self.poll_brief, daemon=True).start()
        if self.right_mode == 'claude':
            threading.Thread(target=self.poll_claude, daemon=True).start()
        if self.use_mic:
            threading.Thread(target=self.poll_mic, daemon=True).start()
            threading.Thread(target=self.follow_mic, daemon=True).start()
            self.root.after(1000, self.refresh_mic)
        self.root.after(0, self.draw)
        self.root.after(1000, self.housekeeping)

    def pause(self):
        self.paused = not self.paused

    def refresh(self):
        self.next_crypto = self.next_stocks = 0

    def poll_brief(self):
        while not self.shutdown.is_set():
            try:
                brief = fetch_brief()
                with self.lock:
                    self.brief, self.brief_error = brief, None
                wait = self.config.get('brief_refresh_seconds', 300)
            except Exception as error:
                with self.lock:
                    self.brief_error = str(error)
                wait = 60
            self.shutdown.wait(wait)

    def poll_mic(self):
        """Nova's mic state about once a second (GET /api/mic: a few dozen bytes over one kept-alive
        connection), every 5 s while she is down."""
        import http.client
        connection = None
        while not self.shutdown.is_set():
            try:
                connection = connection or http.client.HTTPConnection('127.0.0.1', registry.PORTS['nova'], timeout=2)
                connection.request('GET', '/api/mic', headers=nova_headers())
                reply = connection.getresponse()
                body = reply.read()
                state = json.loads(body) if reply.status == 200 else None
            except Exception:
                state = None
                if connection:
                    connection.close()
                connection = None
            with self.lock:
                self.take_mic(state)
            self.mic_wake.wait(self.config.get('mic_refresh_seconds', 1) if state else 5)
            self.mic_wake.clear()

    def take_mic(self, state):
        """Her own answer. Just after a switch she may still give the old one (opening the microphone takes up
        to a second), which would flick the icon back: what was said then stands. Call with the lock held."""
        if state and self.mic_state and time.monotonic()-self.mic_told < MIC_SETTLE:
            state = dict(state, listening=self.mic_state.get('listening'))
        self.mic_state = state

    def switched_mic(self, on):
        with self.lock:
            if self.mic_state is not None:
                self.mic_state = dict(self.mic_state, listening=on, hearing=False)
                self.mic_told = time.monotonic()

    def follow_mic(self):
        """Her microphone was switched, on her page, the Stream Deck or the mouse: the wall says so at once."""
        change = None
        while not self.shutdown.is_set():
            try:
                on, now = nova.news(change)
                if change is not None and now != change:
                    self.switched_mic(on)
                change = now
            except (OSError, ValueError, KeyError):
                change = None
                self.shutdown.wait(2)

    def refresh_mic(self):
        """The strip is drawn once a second; a switched microphone is drawn between."""
        with self.lock:
            look = mic_look(self.mic_state)
        if look != self.mic_drawn:
            self.draw_mic()
        self.root.after(50, self.refresh_mic)

    def mic_box(self):
        x0 = self.middle_end + GAP
        return x0, x0 + MIC_WIDTH

    def click(self, event):
        """A click on the mic switches Nova's microphone, as the mouse's side button does."""
        x0, x1 = self.mic_box()
        if not self.use_mic or not x0 <= event.x <= x1:
            return
        with self.lock:
            if self.mic_state is None:
                return
            on = not self.mic_state.get('listening')
        self.switched_mic(on)
        threading.Thread(target=nova.listen, args=(on,), daemon=True).start()
        self.root.after(400, self.mic_wake.set)    # show the new state without waiting for the next poll

    def draw_mic(self):
        x0, x1 = self.mic_box()
        with self.lock:
            look = mic_look(self.mic_state)
        self.mic_drawn = look
        key = ('mic', look)
        if key not in self.emoji_cache:
            from PIL import ImageTk
            self.emoji_cache[key] = ImageTk.PhotoImage(mic_icon(look, 30))
        self.tile(x0, x1)
        self.canvas.create_image((x0 + x1) / 2, self.height / 2, image=self.emoji_cache[key])

    def poll_claude(self):
        from deskkit import claude_usage
        good = 0.0
        while not self.shutdown.is_set():
            try:
                found = claude_usage.fetch()
                with self.lock:
                    self.claude, self.claude_error = found, None
                good = time.time()
                wait = self.config.get('claude_refresh_seconds', 300)
            except claude_usage.UsageError as error:
                with self.lock:
                    self.claude_error = str(error)    # keeps the last figures, if any
                wait = error.retry
            claude_usage.share(CLAUDE_LIMITS, self.claude, self.claude_error, good)
            self.shutdown.wait(wait)

    def draw_claude(self):
        """Claude's weekly limits, a row each: the name, the percentage still left and a meter of what is left
        (amber at 30% left, red at 10%)."""
        canvas, center, end = self.canvas, self.height / 2, self.width - 8
        with self.lock:
            found, error = self.claude, self.claude_error
        self.tile(self.right + GAP, end)
        x, room = self.right + GAP + 12, end - self.right - GAP - 24
        if not found:
            canvas.create_text(x, center - 10, text='CLAUDE', fill=DIM, font=self.label_font, anchor='w')
            canvas.create_text(x, center + 10, text=self.fit(error or 'Checking usage…', self.detail_font, room),
                               fill=DIM, font=self.detail_font, anchor='w')
            return
        rows = found[:2]
        label_width = max(self.label_font.measure(limit['label']) for limit in rows)
        value_width = self.hour_font.measure('100% left')
        for row, limit in enumerate(rows):
            y = center - 11 + row * 22 if len(rows) > 1 else center
            canvas.create_text(x, y, text=limit['label'], fill=DIM, font=self.label_font, anchor='w')
            value_x = x + label_width + 8
            left = remaining(limit['percent'])
            level = BAD if left <= 10 else WARN if left <= 30 else ACCENT
            x0, x1 = value_x + value_width + 10, x + room
            canvas.create_line(x0 + 1, y, x1 - 1, y, fill=LINE, width=3, capstyle='round')
            if left:
                canvas.create_line(x0 + 1, y, x0 + 1 + (x1 - x0 - 2) * left / 100, y, fill=level, width=3,
                                   capstyle='round')
            canvas.create_text(value_x + value_width, y, text=f'{left}% left',
                               fill=TEXT if level == ACCENT else level, font=self.hour_font, anchor='e')
        if error:    # figures are from the last good check
            canvas.create_oval(end - 9, INSET + 5, end - 5, INSET + 9, fill=WARN, outline='')

    def draw_ends(self):
        """Whatever sits at the two ends: the brief's weather (and calendar), Claude's limits."""
        if self.prices:    # cover the tape where it runs under the ends, fading into them
            if self.left:
                self.canvas.create_rectangle(0, 0, self.left, self.height, fill=BACK, outline='')
            if self.middle_end < self.width:
                self.canvas.create_rectangle(self.middle_end, 0, self.width, self.height, fill=BACK, outline='')
            self.canvas.create_image(self.left, 0, image=self.edge_left, anchor='nw')
            self.canvas.create_image(self.middle_end - 28, 0, image=self.edge_right, anchor='nw')
        if self.use_brief:
            self.draw_brief()
        if self.right_mode == 'claude':
            self.draw_claude()
        if self.use_mic:
            self.draw_mic()

    def emoji(self, icon, size):
        """A colour emoji as a Tk image (Tk itself draws them flat or not at all)."""
        key = (icon, size)
        if key not in self.emoji_cache:
            image = None
            icon = (icon or '').replace('\ufe0f', '')
            if icon:
                try:
                    from PIL import Image, ImageDraw, ImageFont, ImageTk
                    font = ImageFont.truetype(r'C:\Windows\Fonts\seguiemj.ttf', size)
                    canvas = Image.new('RGBA', (size * 3, size * 2))
                    ImageDraw.Draw(canvas).text((0, 0), icon, font=font, embedded_color=True)
                    box = canvas.getbbox()
                    if box:
                        image = ImageTk.PhotoImage(canvas.crop(box))
                except Exception:
                    image = None
            self.emoji_cache[key] = image
        return self.emoji_cache[key]

    def fit(self, text, font, width):
        if font.measure(text) <= width:
            return text
        while text and font.measure(text + '…') > width:
            text = text[:-1]
        return text.rstrip() + '…'

    def sky_icon(self, entry, size):
        """The drawn icon for a brief entry's weather code, or its emoji when the code is unknown."""
        key = (entry.get('code'), bool(entry.get('day', True)), size)
        if key not in self.emoji_cache:
            try:
                from PIL import ImageTk
                image = weather_icon(key[0], key[1], size)
                self.emoji_cache[key] = ImageTk.PhotoImage(image) if image else None
            except Exception:
                self.emoji_cache[key] = None
        return self.emoji_cache[key] or self.emoji(entry.get('icon'), size)

    def tile(self, x0, x1):
        """A rounded panel from x0 to x1, the strip's height less the inset."""
        size = (round(x1 - x0), self.height - INSET * 2)
        if size not in self.tile_cache:
            from PIL import Image, ImageDraw, ImageTk
            big = Image.new('RGB', (size[0] * 4, size[1] * 4), BACK)
            ImageDraw.Draw(big).rounded_rectangle((0, 0, big.width - 1, big.height - 1), radius=44,
                                                  fill=SURFACE, outline=LINE, width=4)
            self.tile_cache[size] = ImageTk.PhotoImage(big.resize(size, Image.LANCZOS))
        self.canvas.create_image(round(x0), INSET, image=self.tile_cache[size], anchor='nw')

    def draw_weather(self, weather):
        canvas, center, end = self.canvas, self.height / 2, self.left - GAP
        now = weather.get('now') or {}
        if 'temp' not in now:
            self.tile(8, end)
            note = weather.get('error') or weather.get('skipped') or 'Weather unavailable'
            canvas.create_text(26, center, text=self.fit(bmp(note), self.detail_font, end - 44),
                               fill=DIM, font=self.detail_font, anchor='w')
            return
        hours = (weather.get('hours') or [])[1:5]
        split = NOW_WIDTH if hours else end
        self.tile(8, split)
        icon = self.sky_icon(now, 38)
        if icon:
            canvas.create_image(40, center, image=icon)
        temp = f"{now['temp']}°F"
        canvas.create_text(68, center - 1, text=temp, fill=TEXT, font=self.temp_font, anchor='w')
        x = 76 + self.temp_font.measure(temp)
        metric = f"{celsius(now['temp'])}°C"
        canvas.create_text(x, center - 1, text=metric, fill=TEXT_2, font=self.metric_font, anchor='w')
        x += self.metric_font.measure(metric) + 12
        limit = split - 14
        day = (weather.get('days') or [{}])[0]
        sky = self.fit(bmp(now.get('sky', '')).capitalize(), self.sky_font, limit - x)
        canvas.create_text(x, center - 11, text=sky, fill=TEXT, font=self.sky_font, anchor='w')
        rain = f"{day['rain']}% rain" if day.get('rain') else ''
        rain_x = x + self.sky_font.measure(sky) + 10
        if rain and rain_x + self.detail_font.measure(rain) <= limit:
            canvas.create_text(rain_x, center - 11, text=rain, fill=RAIN, font=self.detail_font, anchor='w')
        feels = now.get('feels')
        detail = f"Feels {feels}°F / {celsius(feels)}°C" if isinstance(feels, (int, float)) else 'Feels ?'
        if 'hi' in day:
            detail += f"  ·  ↑{day['hi']}° ↓{day['lo']}°"
        canvas.create_text(x, center + 11, text=self.fit(detail, self.detail_font, limit - x),
                           fill=DIM, font=self.detail_font, anchor='w')
        if not hours:
            return
        self.tile(split + GAP, end)
        column = (end - split - GAP - 12) / 4
        for i, hour in enumerate(hours):
            middle = split + GAP + 6 + column * (i + .5)
            canvas.create_text(middle, center - 18, text=hour.get('time', ''), fill=DIM, font=self.small_font)
            value = hour.get('temp')
            temp = f"{value}°"
            x = middle - (25 + self.hour_font.measure(temp)) / 2
            small = self.sky_icon(hour, 20)
            if small:
                canvas.create_image(x + 10, center, image=small)
            canvas.create_text(x + 25, center, text=temp, fill=TEXT, font=self.hour_font, anchor='w')
            if isinstance(value, (int, float)):
                canvas.create_text(middle, center + 18, text=f"{celsius(value)}°C", fill=TEXT_2, font=self.small_font)

    def draw_today(self, today):
        canvas, center, x0, end = self.canvas, self.height / 2, self.right + GAP + 18, self.width - 8
        self.tile(self.right + GAP, end)
        if today.get('error') or today.get('skipped'):
            note = today.get('error') or today.get('skipped')
            canvas.create_text(x0, center, text=self.fit(bmp(note), self.detail_font, end - 18 - x0),
                               fill=DIM, font=self.detail_font, anchor='w')
            return
        items = today_items(today)
        if not items:
            canvas.create_text(x0, center, text='Nothing on the calendar today', fill=DIM,
                               font=self.title_font, anchor='w')
            return
        pages = math.ceil(len(items) / 2)
        page = int(time.time() // 6) % pages
        for row, (_at, icon, label, text, color) in enumerate(items[page * 2:page * 2 + 2]):
            y = center - 12 + row * 24 if len(items) > 1 else center
            canvas.create_text(x0, y, text=self.fit(bmp(label), self.label_font, 88), fill=DIM,
                               font=self.label_font, anchor='w')
            tx = x0 + 96
            image = self.emoji(icon, 18) if icon else None
            if image:
                canvas.create_image(tx + 9, y, image=image)
                tx += 26
            room = end - 18 - tx - (14 if pages > 1 else 0)
            canvas.create_text(tx, y, text=self.fit(bmp(text), self.title_font, room), fill=color,
                               font=self.title_font, anchor='w')
        for dot in range(pages if pages > 1 else 0):    # one dot per page, the page showing in the accent
            y = center + (dot - (pages - 1) / 2) * min(9, 40 / pages)
            canvas.create_oval(end - 17, y - 2, end - 13, y + 2, fill=ACCENT if dot == page else LINE, outline='')

    def draw_brief(self):
        with self.lock:
            brief, error = self.brief, self.brief_error
        if brief is None:
            self.tile(8, self.left - GAP)
            if self.right_mode == 'today':
                self.tile(self.right + GAP, self.width - 8)
            note = 'Waiting for Nova\'s brief…' if not error else 'Brief unavailable (is Nova running?)'
            self.canvas.create_text(26, self.height / 2, text=note, fill=DIM, font=self.detail_font, anchor='w')
            return
        self.draw_weather(brief['weather'])
        if self.right_mode == 'today':
            self.draw_today(brief['today'])

    def hide_taskbar(self):
        for hwnd in taskbars(self.rect):
            self.layout.u.ShowWindowAsync(hwnd, 0)

    def poll(self):
        self.next_crypto = self.next_stocks = 0
        with ThreadPoolExecutor(max_workers=4) as pool:
            while not self.shutdown.is_set():
                now, work = time.time(), []
                if now >= self.next_crypto:
                    work += [(s, 'crypto') for s in self.config['crypto']]
                    self.next_crypto = now + self.config.get('crypto_refresh_seconds', 5)
                if now >= self.next_stocks:
                    work += [(s, 'stock') for s in self.config['stocks']]
                    self.next_stocks = now + self.config.get('stock_refresh_seconds', 30)
                futures = {(s, k): pool.submit(fetch_quote, s, k) for s, k in work}
                for (symbol, kind), future in futures.items():
                    try:
                        quote = future.result()
                        with self.lock:
                            self.quotes[symbol] = quote
                            self.history.setdefault(symbol, deque(maxlen=24)).append(quote['price'])
                            self.errors.pop(symbol, None)
                    except Exception as error:
                        with self.lock:
                            self.errors[symbol] = str(error)
                if work:
                    with self.lock:
                        state = dict(updated=time.time(), quotes=dict(self.quotes), errors=dict(self.errors))
                    temp = STATE.with_suffix('.tmp')
                    temp.write_text(json.dumps(state, indent=2))
                    temp.replace(STATE)
                self.shutdown.wait(1)

    def make_artwork(self):
        from PIL import Image, ImageTk
        background = Image.new('RGB', (self.width, self.height))
        colors = []
        for y in range(self.height):
            mix = y/max(self.height-1, 1)
            colors.append(tuple(round(a+(b-a)*mix) for a,b in zip((27,26,24),(27,26,24))))
        for y,color in enumerate(colors):
            for x in range(self.width):background.putpixel((x,y),color)
        self.background = ImageTk.PhotoImage(background)
        edges = []
        for flip in (False, True):
            edge = Image.new('RGBA', (28,self.height))
            for x in range(28):
                alpha = round(245*((x if flip else 27-x)/27)**1.3)
                for y,color in enumerate(colors):edge.putpixel((x,y),(*color,alpha))
            edges.append(ImageTk.PhotoImage(edge))
        self.edge_left,self.edge_right = edges

    def pair_columns(self, members):
        """For a two-row tile: each row's label and font, then the label and value column widths."""
        labels = [(ARROWS.get(label, label), self.hour_font if label in ARROWS else self.stat_label_font)
                  for label, _value, _widest, _meter in members]
        return (labels, max(font.measure(text) for text, font in labels),
                max(self.hour_font.measure(widest) for _label, _value, widest, _meter in members))

    def tile_need(self, members):
        """The least width a tile can have."""
        if len(members) == 1:
            label, _value, widest, _meter = members[0]
            return max(self.stat_value_font.measure(widest), self.stat_label_font.measure(label)) + 24
        _labels, label_width, value_width = self.pair_columns(members)
        metered = any(meter is not None for _label, _value, _widest, meter in members)
        return label_width + 8 + value_width + (60 if metered else 0) + 24

    def draw_meter(self, x0, x1, y, meter):
        level = BAD if meter >= 90 else WARN if meter >= 70 else ACCENT
        self.canvas.create_line(x0 + 1, y, x1 - 1, y, fill=LINE, width=3, capstyle='round')
        self.canvas.create_line(x0 + 1, y, x0 + 1 + (x1 - x0 - 2) * min(max(meter, 0), 100) / 100, y,
                                fill=level, width=3, capstyle='round')
        return level if meter >= 70 else TEXT

    def draw_stats(self):
        """Hardware figures as tiles spread evenly between the weather and today. A lone figure is a
        label over its value and a level meter; paired figures take a row each, the meter alongside."""
        canvas, center = self.canvas, self.height / 2
        canvas.delete('all')
        tiles = stat_tiles(self.hardware.modules(), self.config.get('disks', False))
        start, end = max(self.left, 8), min(self.middle_end, self.width - 8)
        needs = [self.tile_need(members) for members in tiles]
        while len(needs) > 1 and sum(needs) + GAP * (len(needs) - 1) > end - start:
            needs.pop()    # too narrow for them all: the last figures go first
        spare = (end - start - GAP * (len(needs) - 1) - sum(needs)) / len(needs)
        left = start
        for members, need in zip(tiles, needs):
            x0, x1 = round(left), round(left + need + spare)
            left += need + spare + GAP
            self.tile(x0, x1)
            x, room = x0 + 12, x1 - x0 - 24
            if len(members) == 1:
                label, value, _widest, meter = members[0]
                canvas.create_text(x, center - 16, text=label, fill=DIM, font=self.stat_label_font, anchor='w')
                color = TEXT if meter is None else self.draw_meter(x, x + room, center + 19, meter)
                canvas.create_text(x, center + 2, text=self.fit(value, self.stat_value_font, room), fill=color,
                                   font=self.stat_value_font, anchor='w')
                continue
            labels, label_width, value_width = self.pair_columns(members)
            for row, ((text, font), (_label, value, _widest, meter)) in enumerate(zip(labels, members)):
                y = center - 11 + row * 22
                canvas.create_text(x, y, text=text, fill=DIM, font=font, anchor='w')
                value_x = x + label_width + 8
                color = TEXT if meter is None else self.draw_meter(value_x + value_width + 12, x + room, y, meter)
                canvas.create_text(value_x, y, text=value, fill=color, font=self.hour_font, anchor='w')
        self.draw_ends()
        canvas.create_line(0, 0, self.width, 0, fill=LINE)
        self.root.after(1000, self.draw)

    def draw(self):
        if not self.prices:
            self.draw_stats()
            return
        now = time.perf_counter()
        if not self.paused and not self.hovered:
            self.position += min(now-self.last_tick,.1)*self.config.get('scroll_pixels_per_second',70)
        self.last_tick = now
        self.canvas.delete('all')
        self.canvas.create_image(0,0,image=self.background,anchor='nw')
        with self.lock:
            quotes,errors = dict(self.quotes),dict(self.errors)
            history = {s:list(values) for s,values in self.history.items()}
        cells = []
        for symbol in self.config['crypto']+self.config['stocks']:
            quote = quotes.get(symbol)
            price = f"${quote['price']:,.2f}" if quote else ('unavailable' if symbol in errors else 'loading…')
            width = max(255, 171+self.price_font.measure(price))
            cells.append((symbol,quote,price,width))
        total = sum(cell[3] for cell in cells)
        self.position %= max(total,1)
        for repeat in range(math.ceil(self.width/max(total,1))+1):
            x = -self.position+repeat*total
            for symbol,quote,price,width in cells:
                if x+width>0 and x<self.width:
                    center = self.height/2
                    name_x = x+26
                    self.canvas.create_text(name_x,center-12,text=symbol,fill='#ece8e1',font=self.symbol_font,anchor='w')
                    stale = quote and time.time()-quote['fetched']>(30 if quote['kind']=='crypto' else 120)
                    context = '24H' if quote and quote['kind']=='crypto' else ('CLOSE' if quote and quote['session']=='CLOSE' else 'SESSION')
                    self.canvas.create_text(name_x+1,center+15,text=context,fill='#8a847a',font=self.small_font,anchor='w')
                    price_x = x+96
                    self.canvas.create_text(price_x,center-12,text=price,fill='#ece8e1',font=self.price_font,anchor='w')
                    if quote:
                        positive = quote['change']>=0
                        color = '#d9a657' if stale else ('#7fbf8f' if positive else '#e06c6c')
                        arrow = '▲' if positive else '▼'
                        change = 'STALE' if stale else f"{arrow} {abs(quote['change']):.2f}%"
                        self.canvas.create_text(price_x,center+15,text=change,fill=color,font=self.change_font,anchor='w')
                        samples = history.get(symbol,[])
                        sx,sy = x+width-69,center+2
                        if len(samples)>=2:
                            lo,hi = min(samples),max(samples)
                            span = hi-lo
                            points = []
                            for i,value in enumerate(samples):
                                points.extend((sx+i*47/(len(samples)-1),sy+14-(value-lo)*23/span if span else sy+3))
                            self.canvas.create_line(*points,fill=color if span else '#8a847a',width=1.5)
                            ex,ey=points[-2:]
                            self.canvas.create_oval(ex-2,ey-2,ex+2,ey+2,fill=color,outline='')
                    self.canvas.create_line(x+width-1,17,x+width-1,self.height-17,fill='#3a3834')
                x += width
        self.draw_ends()
        self.canvas.create_line(0,0,self.width,0,fill='#3a3834')
        self.root.after(20,self.draw)

    def housekeeping(self):
        if STOP.exists():
            self.close()
            return
        self.hide_taskbar()
        # The strip has been found running but hidden (the taskbar under it hidden too): show it again.
        if not self.layout.u.IsWindowVisible(self.hwnd):
            self.layout.u.ShowWindowAsync(self.hwnd, 4)
            self.layout.u.SetWindowPos(self.hwnd, w.HWND(-1), self.rect[0], self.rect[3]-self.height,
                                       self.width, self.height, 0x0010)
        self.root.after(1500, self.housekeeping)

    def close(self):
        self.shutdown.set()
        for hwnd in taskbars(self.rect):
            self.layout.u.ShowWindowAsync(hwnd, 8)
        self.root.destroy()

    def run(self):
        try:
            self.root.mainloop()
        finally:
            for hwnd in taskbars(self.rect):
                self.layout.u.ShowWindowAsync(hwnd, 8)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--stop', action='store_true')
    parser.add_argument('--check-feeds', action='store_true')
    parser.add_argument('--watch-parent', type=int)
    parser.add_argument('--monitor')
    args = parser.parse_args()
    if args.check_feeds:
        config = json.loads(CONFIG.read_text())
        for kind in ('crypto', 'stocks'):
            for symbol in config[kind]:
                print(json.dumps(fetch_quote(symbol, 'stock' if kind=='stocks' else kind)))
        return
    if args.stop:
        STOP.touch()
        return
    if args.watch_parent:
        watchdog(args.watch_parent, list(map(int, args.monitor.split(','))))
        return
    from deskkit import app, registry
    mutex = app.single_instance(registry.MUTEX['market_ticker'])
    if not mutex:
        return
    if STOP.exists():
        STOP.unlink()
    try:
        Ticker().run()
    finally:
        app.release(mutex)

if __name__ == '__main__':
    main()
