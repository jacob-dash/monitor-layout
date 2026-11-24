"""Self-hosted market wall: live price tiles with charts on the right monitor, with a local control page."""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import ctypes as c
import ctypes.wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
import queue
import struct
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request

BASE = Path(__file__).resolve().parent
PAGES = BASE / 'market-wall'
STATE = BASE / 'market-wall-state.json'
STOP = BASE / 'market-wall.stop'
LOG = BASE / 'market-wall-error.log'
SITE_LOG = BASE / 'market-wall-site-error.log'
SITE_DATA = Path(os.environ.get('LOCALAPPDATA') or BASE) / 'PepsiWallSite'  # the site window's own browser profile (its sign-in)
SITE_MUTEX = 'Local\\PepsiWallSite'
PRIVACY = BASE / 'MessengerDock' / 'MonitorPrivacy.status'
area = {}  # where the chart tiles are inside the wall's window, as its page last reported it (CSS pixels and their scale)
PORT, MAX_SYMBOLS = 8792, 24
# Most candles a tile draws. Few enough that each is wide enough to read from across the desk: bars are
# merged down to fit, so a stock's day of 78 five-minute bars is drawn as 39 ten-minute candles.
DAY_CANDLES, LONG_CANDLES = 48, 48
SESSION_BARS = 78  # one regular stock session (9:30-16:00) of 5-minute bars
ORIGINS = {f'http://localhost:{PORT}', f'http://127.0.0.1:{PORT}'}
AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36'
# Button label -> Yahoo range, sample interval, seconds a fetched series stays fresh.
HOURS = {'6H': 6, '12H': 12}  # ranges that are the last so many hours of trading, in 5-minute bars
RANGES = {'6H': ('5d', '5m', 30), '12H': ('5d', '5m', 30), '1D': ('1d', '5m', 30), '5D': ('5d', '30m', 300), '1M': ('1mo', '90m', 900), '3M': ('3mo', '1d', 3600),
          '6M': ('6mo', '1d', 3600), '1Y': ('1y', '1d', 3600), '2Y': ('2y', '1wk', 6*3600), '5Y': ('5y', '1wk', 6*3600),
          '10Y': ('10y', '1mo', 12*3600), 'MAX': ('max', '1mo', 12*3600)}
DEFAULT = [('SPY', 'S&P 500 ETF'), ('QQQ', 'Nasdaq 100 ETF'), ('NVDA', 'NVIDIA'), ('AAPL', 'Apple'), ('MSFT', 'Microsoft'),
           ('TSLA', 'Tesla'), ('BTC-USD', 'Bitcoin'), ('ETH-USD', 'Ethereum'), ('AMZN', 'Amazon')]  # nine: a 3x3 wall

# The strip across the top of the wall: index futures and the macro numbers that frame the day.
STRIP = [('ES=F', 'S&P fut'), ('NQ=F', 'Nasdaq fut'), ('YM=F', 'Dow fut'), ('RTY=F', 'Russell fut'), ('^VIX', 'VIX'),
         ('^TNX', '10Y yield'), ('DX-Y.NYB', 'Dollar'), ('GC=F', 'Gold'), ('CL=F', 'Oil'), ('BTC-USD', 'Bitcoin')]
SECTORS = [('XLK', 'Tech'), ('XLC', 'Comms'), ('XLY', 'Discr'), ('XLF', 'Fin'), ('XLV', 'Health'), ('XLI', 'Indus'),
           ('XLP', 'Staples'), ('XLE', 'Energy'), ('XLB', 'Mater'), ('XLU', 'Util'), ('XLRE', 'REIT')]
# Breadth is counted over the S&P 100: how many of its members are up on the day and how many are down.
SP100 = ('AAPL ABBV ABT ACN ADBE AIG AMD AMGN AMT AMZN AVGO AXP BA BAC BK BKNG BLK BMY BRK-B C CAT CHTR CL CMCSA COF COP '
         'COST CRM CSCO CVS CVX DE DHR DIS DOW DUK EMR EXC F FDX GD GE GILD GM GOOG GOOGL GS HD HON IBM INTC INTU JNJ JPM '
         'KHC KO LIN LLY LMT LOW MA MCD MDLZ MDT MET META MMM MO MRK MS MSFT NEE NFLX NKE NVDA ORCL PEP PFE PG PM PYPL '
         'QCOM RTX SBUX SCHW SO SPG T TGT TMO TMUS TSLA TXN UNH UNP UPS USB V VZ WFC WMT XOM').split()
# Each list scrolls on the wall; Yahoo hands out at most 250 a request (its screens hold roughly 100-300).
SCANS = [('gainers', 'day_gainers', 250), ('losers', 'day_losers', 250), ('active', 'most_actives', 250)]
side = dict(at=0, breadth=None, sectors=[], movers={})  # the slower-moving panels, refreshed once a minute

lock = threading.Lock()
state = dict(version=1, range='1D', dense=True, strip=True, symbols=[dict(symbol=symbol, name=name) for symbol, name in DEFAULT])
cache = {}  # (symbol, range) -> (fetched at, tile data)
pool = ThreadPoolExecutor(max_workers=6)
live = {}  # symbol -> (price, time it traded) from the streaming feeds
listeners = set()  # one queue per open wall page; every tick is pushed to all of them
sockets = {}  # feed name -> its open websocket, closed to make the feed resubscribe

def fetch(url):
    request = urllib.request.Request(url, headers={'User-Agent': AGENT})
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.load(response)

def coinbase_day(symbol):
    """The last 24 hours of 5-minute bars from Coinbase, oldest first, as (open, high, low, close, time, volume)
    with volume in dollars like Yahoo's. Yahoo's own intraday crypto series can be missing hours. None when
    Coinbase doesn't list the pair or can't be reached."""
    try:
        rows = fetch(f'https://api.exchange.coinbase.com/products/{urllib.parse.quote(symbol)}/candles?granularity=300')
        since = time.time()-86400
        return sorted(((float(o), float(h), float(l), float(c), int(t), float(v)*float(c))
                       for t, l, h, o, c, v in rows if t >= since), key=lambda bar: bar[4])
    except (OSError, ValueError, TypeError):
        return None

def series(symbol, span):
    """Price and candles for one symbol over one range, from Yahoo's chart feed."""
    period, interval, fresh = RANGES[span]
    # 6H and 12H are cut from the same bars as the day: the last 72 or 144 five-minute bars that traded. For a
    # market that never shuts (crypto, and futures but for their daily hour) that is the last 6 or 12 hours by
    # the clock; for a stock it reaches back over the night or the weekend rather than showing an empty chart.
    hours = HOURS.get(span)
    intraday = span == '1D' or bool(hours)
    key, limit = (symbol, span), DAY_CANDLES if intraday else LONG_CANDLES
    held = cache.get(key)
    if held and time.time()-held[0] < fresh:
        return held[1]
    # Crypto trades around the clock and Yahoo starts its "day" at midnight UTC, which would wipe the chart
    # every evening; its day is the last 24 hours instead, fetched from two days of bars. (15-minute bars:
    # Yahoo's two-day 5-minute crypto series has hours of empty bars.)
    rolling = intraday and bool(re.search(r'-(USD|USDT|USDC|EUR|GBP)$', symbol))
    # Everything else's day is the last full session's worth of bars, reaching back into the previous
    # session(s) as needed: before the open it is all of yesterday, at 10 a.m. yesterday's afternoon runs into
    # this morning, after the close it is just today. Five days of bars cover weekends and holidays.
    session = intraday and not rolling
    try:
        result = fetch(f'https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}'
                       f'?interval={"15m" if rolling else interval}'
                       f'&range={"2d" if rolling else "5d" if session else period}')['chart']['result'][0]
        meta = result['meta']
        quote = (result.get('indicators', {}).get('quote') or [{}])[0]
        volumes = quote.get('volume') or []
        bars = [bar+((volumes[n] if n < len(volumes) and isinstance(volumes[n], (int, float)) else 0),)
                for n, bar in enumerate(zip(quote.get('open') or [], quote.get('high') or [], quote.get('low') or [],
                                            quote.get('close') or [], result.get('timestamp') or []))
                if all(isinstance(value, (int, float)) and math.isfinite(value) for value in bar)]
        if rolling:
            since = time.time()-(hours or 24)*3600
            bars = [bar for bar in coinbase_day(symbol) or bars if bar[4] >= since]
        regular = (meta.get('currentTradingPeriod') or {}).get('regular') or {}
        if session:
            bars = bars[-(hours*12 if hours else SESSION_BARS):]
        # Merge neighbouring bars so a tile never has to draw more candles than fit.
        size = max(1, math.ceil(len(bars)/limit))
        # Each candle: open, high, low, close, the time its first bar began, and the volume traded in it.
        candles = [[round(group[0][0], 4), round(max(bar[1] for bar in group), 4), round(min(bar[2] for bar in group), 4),
                    round(group[-1][3], 4), group[0][4], int(sum(bar[5] for bar in group))]
                   for group in (bars[n:n+size] for n in range(0, len(bars), size))]
        price = float(meta['regularMarketPrice'])
        # A day is measured against yesterday's close; longer ranges against where they started.
        # Crypto's rolling day is measured against the price 24 hours ago.
        # (On a five-day fetch chartPreviousClose is the close before the five days; previousClose is yesterday's.)
        # The hour ranges, like the long ones, are measured against where they started.
        start = (meta.get('previousClose') or meta.get('chartPreviousClose')) if session and not hours else (bars[0][0] if bars else None)
        start = float(start) if start else price
        always = meta.get('instrumentType') == 'CRYPTOCURRENCY'
        tile = dict(symbol=symbol, price=price, start=start, change=(price/start-1)*100 if start else 0,
                    currency=meta.get('currency') or '', name=meta.get('shortName') or meta.get('longName') or '',
                    high=meta.get('regularMarketDayHigh'), low=meta.get('regularMarketDayLow'),
                    open=always or regular.get('start', 0) <= time.time() < regular.get('end', 0),
                    candles=candles, at=time.time(),
                    # Where today's session begins on a chart that also shows yesterday's (the wall marks it).
                    session=regular.get('start') if session and candles and candles[0][4] < regular.get('start', 0) else None)
    except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
        if held:
            return dict(held[1], stale=True)  # Keep showing the last good numbers.
        return dict(symbol=symbol, error=str(error)[:120] or 'No data')
    cache[key] = (time.time(), tile)
    return tile

def with_live(tile, span):
    """Finish a tile: the streamed price (a chart fetch can be half a minute old) and today's change.

    The percentage on every tile is the day's change, price against the previous close, whatever range the
    chart shows, so it always agrees with the ticker strip and with any other tile.
    """
    tile = dict(tile, range=span)
    if 'price' not in tile:
        return tile
    tick = live.get(tile['symbol'])
    if tick and tick[1] >= tile.get('at', 0):
        tile['price'] = tick[0]
    day = tile if span == '1D' else series(tile['symbol'], '1D')
    tile['day_start'] = day.get('start') or tile['start']
    tile['change'] = (tile['price']/tile['day_start']-1)*100 if tile['day_start'] else 0
    return tile

def board(peek=''):
    """Every tile on the wall's one range. `peek` ("SPY:1M,QQQ:1Y") lets the wall look at single symbols on
    another range for a moment (the mouse wheel over a tile); it is never saved."""
    with lock:
        span, symbols, version = state['range'], [entry['symbol'] for entry in state['symbols']], state['version']
        names = {entry['symbol']: entry.get('name') for entry in state['symbols']}
    spans = {symbol: span for symbol in symbols}
    for part in peek.split(','):
        symbol, _, wanted = part.partition(':')
        if symbol in spans and wanted in RANGES:
            spans[symbol] = wanted
    return dict(version=version, range=span, ranges=list(RANGES),
                # The name chosen when the symbol was added reads better than Yahoo's truncated one.
                tiles=[dict(tile, name=names.get(tile['symbol']) or tile.get('name', ''))
                       for tile in pool.map(lambda symbol: with_live(series(symbol, spans[symbol]), spans[symbol]), symbols)])

def tick(symbol, price, at):
    """One streamed trade or quote: remember it and hand it to every open wall page at once."""
    if not (isinstance(price, float) and math.isfinite(price) and price > 0):
        return
    live[symbol] = (price, at)
    for listener in list(listeners):
        try:
            listener.put_nowait(dict(symbol=symbol, price=price, at=at))
        except queue.Full:
            pass  # A page that stopped reading catches up from the next board refresh.

def fields(data):
    """Just enough protobuf reading for Yahoo's pricing messages: field number -> last value."""
    out, i = {}, 0
    def varint():
        nonlocal i
        value = shift = 0
        while True:
            byte = data[i]
            i += 1
            value |= (byte & 127) << shift
            shift += 7
            if byte < 128:
                return value
    while i < len(data):
        key = varint()
        number, kind = key >> 3, key & 7
        if kind == 0:
            out[number] = varint()
        elif kind == 1:
            out[number], i = data[i:i+8], i+8
        elif kind == 2:
            size = varint()
            out[number], i = data[i:i+size], i+size
        elif kind == 5:
            out[number], i = struct.unpack('<f', data[i:i+4])[0], i+4
        else:
            break
    return out

def feed(name, url, subscribe, read, wanted, always=()):
    """Keep one streaming connection open for the symbols it should carry, reconnecting when it drops."""
    try:
        import websocket
    except ImportError:
        return  # Without the websocket-client package the wall falls back to its periodic refresh.
    while True:
        with lock:
            symbols = [entry['symbol'] for entry in state['symbols'] if wanted(entry['symbol'])]
        symbols += [symbol for symbol in always if symbol not in symbols]
        if symbols:
            def opened(socket, symbols=symbols):
                for message in subscribe(symbols):
                    socket.send(json.dumps(message))
            def received(socket, message):
                try:
                    read(json.loads(message))
                except (ValueError, KeyError, TypeError, IndexError):
                    pass  # Not a price message.
            sockets[name] = websocket.WebSocketApp(url, header=['User-Agent: '+AGENT, 'Origin: https://finance.yahoo.com'],
                                                   on_open=opened, on_message=received)
            sockets[name].run_forever(ping_interval=30, ping_timeout=10)
        time.sleep(2)

def read_yahoo(message):
    data = fields(base64.b64decode(message['message']))
    symbol = data[1].decode()
    if not is_crypto(symbol) or symbol not in live:  # Coinbase is the faster source for the coins it lists.
        stamp = data.get(3, 0)
        tick(symbol, float(data[2]), (stamp >> 1 ^ -(stamp & 1))/1000 or time.time())  # field 3 is a zigzag-encoded time in ms

def read_coinbase(message):
    if message.get('type') == 'ticker':
        tick(message['product_id'], float(message['price']), time.time())

def is_crypto(symbol):
    return bool(re.fullmatch(r'[A-Z0-9]{2,10}-USD', symbol))

def resubscribe():
    for socket in list(sockets.values()):
        try:
            socket.close()  # Each feed loop reconnects with the current symbol list.
        except Exception:
            pass

def day_moves(symbols):
    """Today's percentage change for many symbols at once (Yahoo's spark feed takes twenty per request)."""
    moves = {}
    for n in range(0, len(symbols), 20):
        reply = fetch('https://query1.finance.yahoo.com/v7/finance/spark?range=1d&interval=1d&symbols='+','.join(symbols[n:n+20]))
        for entry in reply.get('spark', {}).get('result') or []:
            meta = ((entry.get('response') or [{}])[0]).get('meta') or {}
            price, before = meta.get('regularMarketPrice'), meta.get('chartPreviousClose') or meta.get('previousClose')
            if price and before:
                moves[entry['symbol']] = (price/before-1)*100
    return moves

def extras():
    """The strip (futures and macro, live) and the side panels (breadth, sectors, movers; a minute old at most)."""
    if time.time()-side['at'] > 60:
        side['at'] = time.time()  # claimed first, so a burst of requests starts one refresh, not several
        try:
            moves = day_moves(SP100)
            if len(moves) > 50:
                side['breadth'] = dict(up=sum(1 for move in moves.values() if move > 0), down=sum(1 for move in moves.values() if move < 0), of=len(moves))
            sector = day_moves([symbol for symbol, _ in SECTORS])
            side['sectors'] = [dict(name=name, change=sector[symbol]) for symbol, name in SECTORS if symbol in sector]
        except (OSError, ValueError, KeyError, TypeError):
            pass  # Keep the previous numbers.
        for key, scan, count in SCANS:
            try:
                quotes = fetch(f'https://query1.finance.yahoo.com/v1/finance/screener/predefined/saved?scrIds={scan}&count={count}')['finance']['result'][0]['quotes']
                side['movers'][key] = [dict(symbol=quote['symbol'], name=quote.get('shortName') or '', price=quote.get('regularMarketPrice'),
                                            change=quote.get('regularMarketChangePercent') or 0) for quote in quotes[:count]]
            except (OSError, ValueError, KeyError, TypeError, IndexError):
                pass
    strip = []
    for (symbol, label), tile in zip(STRIP, pool.map(lambda entry: with_live(series(entry[0], '1D'), '1D'), STRIP)):
        if 'price' in tile:
            strip.append(dict(symbol=symbol, label=label, price=tile['price'], change=tile['change'], day_start=tile['day_start'], open=tile['open']))
    return dict(strip=strip, breadth=side['breadth'], sectors=side['sectors'], movers=side['movers'])

def search(query):
    found = fetch('https://query2.finance.yahoo.com/v1/finance/search?newsCount=0&quotesCount=10&q='+urllib.parse.quote_plus(query))
    return [dict(symbol=item['symbol'], name=item.get('shortname') or item.get('longname') or '',
                 kind=(item.get('quoteType') or '').title(), exchange=item.get('exchDisp') or '')
            for item in found.get('quotes', []) if item.get('symbol')]

def save():
    temporary = STATE.with_suffix('.tmp')
    temporary.write_text(json.dumps(state, indent=2), encoding='utf-8')
    temporary.replace(STATE)

def fill(window):
    """Keep the page as large as its window. At some starts the browser inside is left the size the window's
    inside had before its border was taken off, 22 pixels short on the right and 56 at the bottom, and it only
    catches up when the window next changes size. So when the two differ, the window is made one pixel
    smaller and put back, which is such a change."""
    user, rect = c.windll.user32, c.wintypes.RECT
    user.FindWindowExW.restype = c.c_void_p
    user.FindWindowExW.argtypes = [c.c_void_p, c.c_void_p, c.c_wchar_p, c.c_wchar_p]
    user.GetWindowRect.argtypes = [c.c_void_p, c.POINTER(rect)]
    user.SetWindowPos.argtypes = [c.c_void_p, c.c_void_p, c.c_int, c.c_int, c.c_int, c.c_int, c.c_uint]
    try:
        form = window.native.Handle.ToInt64()
    except Exception:
        return  # the window is not up yet, or is closing
    browser = user.FindWindowExW(user.FindWindowExW(form, None, None, None), None, 'Chrome_WidgetWin_0', None)
    outer, inner = rect(), rect()
    if not browser or not user.GetWindowRect(form, c.byref(outer)) or not user.GetWindowRect(browser, c.byref(inner)):
        return
    width, height = outer.right-outer.left, outer.bottom-outer.top
    if abs(width-(inner.right-inner.left)) > 2 or abs(height-(inner.bottom-inner.top)) > 2:
        for less in (1, 0):
            user.SetWindowPos(form, None, 0, 0, width-less, height-less, 0x0002 | 0x0004 | 0x0010)  # size only: no move, reorder or focus

def held(name):
    """Whether a program on this PC holds the named mutex, which is how the helpers say they are running."""
    kernel = c.WinDLL('kernel32')
    kernel.OpenMutexW.restype = c.c_void_p
    kernel.CloseHandle.argtypes = [c.c_void_p]
    handle = kernel.OpenMutexW(0x00100000, False, name)  # SYNCHRONIZE
    if handle:
        kernel.CloseHandle(handle)
    return bool(handle)

started_site = 0
def ensure_site():
    """Start the site window's own program (this script with --site) while a site is set and it is not running."""
    global started_site
    with lock:
        wanted = bool((state.get('site') or {}).get('url'))
    if wanted and time.time()-started_site > 5 and not held(SITE_MUTEX):
        started_site = time.time()
        subprocess.Popen([sys.executable, str(Path(__file__).resolve()), '--site'], cwd=BASE)

def run_site():
    """--site: one web site (a work tool, say) as a borderless window of its own, laid exactly over the wall's
    chart tiles while the wall's view is "site" and parked off the screen otherwise, so it stays signed in and
    goes on working (a call, a notification sound) while the charts are showing. Only the candles are covered:
    the strip above them, with the button that swaps the two, and the movers beside them stay in view. It is a
    separate program with a browser profile of its own (SITE_DATA): nothing to do with Edge, so Edge never
    opens a tab in it, and its sign-in is kept between starts. Which site, whether it is showing and where the
    tiles are is read from the wall's own server four times a second. It leaves when the wall stops, when the
    site is removed, or when the wall has not answered for ten seconds."""
    kernel = c.WinDLL('kernel32', use_last_error=True)
    kernel.CreateMutexW.restype = c.c_void_p
    mutex = kernel.CreateMutexW(None, False, SITE_MUTEX)
    if c.get_last_error() == 183:
        return
    def wanted():
        with urllib.request.urlopen(f'http://localhost:{PORT}/api/state', timeout=3) as reply:
            saved = json.load(reply)
        return (saved.get('site') or {}).get('url') or '', saved.get('view') == 'site', saved.get('area') or {}
    try:
        address = wanted()[0]
    except (OSError, ValueError):
        return
    if not address:
        return
    # A calling tool needs the microphone: allow it without a prompt at every start, and sound without a click.
    os.environ['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'] = '--use-fake-ui-for-media-stream --autoplay-policy=no-user-gesture-required'
    import webview
    webview.settings['OPEN_EXTERNAL_LINKS_IN_BROWSER'] = False  # sign-in pages and links stay in this window
    # Not titled "Market Wall": the layout lock and the black-out keys find the wall by that title.
    site = webview.create_window('Wall Site', address, frameless=True, easy_drag=False, on_top=True,
                                 x=-20000, y=-20000, width=1280, height=720, background_color='#1b1a18')
    user, rect = c.windll.user32, c.wintypes.RECT
    user.FindWindowW.restype = c.c_void_p
    user.FindWindowW.argtypes = [c.c_wchar_p, c.c_wchar_p]
    user.GetWindowRect.argtypes = [c.c_void_p, c.POINTER(rect)]
    user.SetWindowPos.argtypes = [c.c_void_p, c.c_void_p, c.c_int, c.c_int, c.c_int, c.c_int, c.c_uint]
    user.GetWindowLongPtrW.restype = user.SetWindowLongPtrW.restype = c.c_ssize_t
    user.GetWindowLongPtrW.argtypes = [c.c_void_p, c.c_int]
    user.SetWindowLongPtrW.argtypes = [c.c_void_p, c.c_int, c.c_ssize_t]
    user.ShowWindow.argtypes = [c.c_void_p, c.c_int]
    def handle(window):
        try:
            return window.native.Handle.ToInt64()
        except Exception:
            return None
    def covered():
        # The black-out keys (End for the wall, Delete for every monitor) must cover this window too: it
        # steps off the screen while they are on. A helper that is not running covers nothing.
        try:
            lines = PRIVACY.read_text(encoding='utf-8', errors='replace').splitlines()
        except OSError:
            return False
        return (any(line.endswith(': covered') and ('(Market Wall)' in line or '(every monitor)' in line) for line in lines)
                and held('Local\\Pepsi.MonitorPrivacy'))
    granted = []
    def permit(sender, request):
        from Microsoft.Web.WebView2.Core import CoreWebView2PermissionState
        request.State = CoreWebView2PermissionState.Allow
    def grant():
        """Whatever a page in this window asks leave for, it gets: notifications (call alerts), the microphone,
        the camera, the clipboard and the rest. It is your own chosen site in a window of its own, and a page
        that is refused leave has no browser bar here to ask you again. Leave that was refused before this
        was in place is kept in the profile, so for the site's own address the three that matter are set to
        allowed outright, and the page is then loaded again (by follow) to see it. Runs on the window's own thread."""
        from Microsoft.Web.WebView2.Core import CoreWebView2PermissionKind as Kind, CoreWebView2PermissionState as State
        core = site.native.browser.webview.CoreWebView2
        if core is None:
            return None  # the browser inside is still starting; tried again in a moment
        if not granted:
            core.PermissionRequested += permit
        granted[:] = [address]
        origin = '{0.scheme}://{0.netloc}'.format(urllib.parse.urlsplit(address))
        for kind in (Kind.Notifications, Kind.Microphone, Kind.Camera):
            core.Profile.SetPermissionStateAsync(kind, origin, State.Allow)
        return None
    def follow():
        nonlocal address
        placed, dressed, quiet, again, noted = None, False, 0, 0, ''
        while not STOP.exists() and quiet < 40:
            time.sleep(0.25)
            try:
                now, showing, tiles = wanted()
                quiet = 0
            except (OSError, ValueError):
                quiet += 1
                continue
            if not now:
                break
            if now != address:
                address = now
                site.load_url(address)
            page, wall = handle(site), user.FindWindowW(None, 'Market Wall')
            if not page:
                continue
            if granted != [address]:
                try:
                    from System import Func, Type
                    site.native.Invoke(Func[Type](grant))
                except Exception as error:
                    problem = f'{type(error).__name__}: {error}'  # usually only that the window is not up yet
                    if problem != noted:
                        noted = problem
                        SITE_LOG.write_text(time.strftime('%Y-%m-%d %H:%M:%S ') + 'Could not set permissions yet: ' + problem + '\n', encoding='utf-8')
                if granted == [address]:
                    again = time.time()+1.5  # once the first load has settled
            elif again and time.time() > again:
                again = 0
                site.load_url(address)
            if not dressed:
                # A tool window: no button on the taskbar and no place in Alt+Tab, like the wall itself.
                user.ShowWindow(page, 0)
                user.SetWindowLongPtrW(page, -20, (user.GetWindowLongPtrW(page, -20) | 0x80) & ~0x40000)
                user.ShowWindow(page, 4)
                # Windows 11 gives a borderless window rounded corners and a hairline frame; the page gets neither, so
                # it meets the panels around it squarely, as the wall does. (33: corner preference, 1 = square.
                # 34: border colour, 0xFFFFFFFE = none.)
                for attribute, value in ((33, 1), (34, 0xFFFFFFFE)):
                    c.windll.dwmapi.DwmSetWindowAttribute(c.c_void_p(page), attribute, c.byref(c.c_uint(value)), 4)
                dressed = True
            where = rect()
            if not (wall and user.GetWindowRect(wall, c.byref(where))):
                continue
            box = (where.left, where.top, where.right-where.left, where.bottom-where.top)
            if tiles:
                # Only the chart tiles, where the wall's page says they are (its pixels times its scale), kept
                # inside the window. Until the page has said, the whole window.
                scale = tiles['scale']
                left, top = min(round(tiles['left']*scale), box[2]-100), min(round(tiles['top']*scale), box[3]-100)
                box = (box[0]+left, box[1]+top, min(round(tiles['width']*scale), box[2]-left), min(round(tiles['height']*scale), box[3]-top))
            place = (showing and not covered(), box)
            if place != placed:
                placed = place
                left, top, width, height = box
                if place[0]:
                    user.SetWindowPos(page, c.c_void_p(-1), left, top, width, height, 0x0010 | 0x0040)  # topmost, shown, focus left alone
                else:
                    # Parked at the same size, so the page inside does not lay itself out again at every swap.
                    user.SetWindowPos(page, None, -32000, -32000, width, height, 0x0004 | 0x0010)
            fill(site)
        try:
            site.destroy()
        except Exception:
            pass
    SITE_DATA.mkdir(parents=True, exist_ok=True)
    webview.start(follow, private_mode=False, storage_path=str(SITE_DATA))
    kernel.CloseHandle.argtypes = [c.c_void_p]
    kernel.CloseHandle(mutex)

def show_wall():
    """The wall as a borderless window of its own (WebView2 through pywebview): no title bar to hide,
    so its tiles can sit flush against the panels around it. Runs until the window closes."""
    # Nova's page, shown inside the wall, listens and speaks: let it use the microphone without a prompt at
    # every start, and play sound without waiting for a click.
    os.environ['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'] = '--use-fake-ui-for-media-stream --autoplay-policy=no-user-gesture-required'
    import webview
    window = webview.create_window('Market Wall', f'http://localhost:{PORT}/wall', frameless=True, easy_drag=False,
                                   x=3840, y=0, width=1280, height=720, background_color='#1b1a18')
    def until_stopped():
        while not STOP.exists():
            time.sleep(1)
            fill(window)
            ensure_site()
        window.destroy()
    # The layout lock (screen_layout.py watch) moves this window into its saved tile.
    webview.start(until_stopped)

def act(request):
    """Apply one change from the control page."""
    do = request.get('do')
    if do == 'open':
        return  # The wall window lives and dies with this program; nothing to open.
    with lock:
        symbols = state['symbols']
        if do == 'add':
            symbol = str(request.get('symbol', '')).strip().upper()
            if not re.fullmatch(r'[A-Z0-9.^=\-]{1,20}', symbol):
                raise ValueError('That does not look like a ticker symbol.')
            if any(entry['symbol'] == symbol for entry in symbols):
                raise ValueError(f'{symbol} is already on the wall.')
            if len(symbols) >= MAX_SYMBOLS:
                raise ValueError(f'The wall holds {MAX_SYMBOLS} symbols. Remove one first.')
            symbols.append(dict(symbol=symbol, name=str(request.get('name', ''))[:80]))
        elif do == 'remove':
            state['symbols'] = [entry for entry in symbols if entry['symbol'] != request.get('symbol')]
        elif do == 'move':
            start, end = request.get('from'), request.get('to')
            if not all(isinstance(n, int) and 0 <= n < len(symbols) for n in (start, end)):
                raise ValueError('Unknown position.')
            symbols.insert(end, symbols.pop(start))
        elif do == 'range' and request.get('range') in RANGES:
            state['range'] = request['range']  # one range for the whole wall
        elif do == 'view' and request.get('view') in ('wall', 'nova', 'site'):
            if request['view'] == 'site' and not (state.get('site') or {}).get('url'):
                raise ValueError('No site is set. Add its address on the control page.')
            state['view'] = request['view']  # what the window shows: the wall, Nova's page over it, or the site window over it
        elif do == 'site':
            # The web site behind the small button beside Nova. An empty address takes the button away.
            url, name = str(request.get('url', '')).strip(), str(request.get('name', '')).strip()[:20] or 'Site'
            if url and not re.fullmatch(r'https?://[^\s"<>]{3,500}', url):
                raise ValueError('The address has to start with https:// or http://')
            state['site'] = dict(name=name, url=url)
            if not url and state.get('view') == 'site':
                state['view'] = 'wall'
        else:
            raise ValueError('Unknown action.')
        state['version'] += 1
        save()
    if do in ('add', 'remove'):
        resubscribe()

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
            if url.path == '/api/board':
                return self.reply(200, board(urllib.parse.parse_qs(url.query).get('peek', [''])[0]))
            if url.path == '/api/extras':
                return self.reply(200, extras())
            if url.path == '/api/stream':
                return self.stream()
            if url.path == '/api/state':
                with lock:
                    return self.reply(200, dict(state, ranges=list(RANGES), limit=MAX_SYMBOLS, area=dict(area)))
            if url.path == '/api/search':
                query = urllib.parse.parse_qs(url.query).get('q', [''])[0].strip()
                return self.reply(200, dict(results=search(query) if query else []))
            self.reply(404, dict(error='Not found'))
        except (OSError, ValueError, KeyError) as error:
            self.reply(502, dict(error=str(error) or 'The market data service did not answer.'))

    def stream(self):
        """Server-sent events: every tick goes to the page the moment it arrives."""
        listener = queue.Queue(maxsize=2000)
        listeners.add(listener)
        try:
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            while not STOP.exists():
                try:
                    data = 'data: '+json.dumps(listener.get(timeout=10))+'\n\n'
                except queue.Empty:
                    data = ': waiting\n\n'  # keeps the connection open through quiet spells
                self.wfile.write(data.encode())
                self.wfile.flush()
        except OSError:
            pass  # The page closed.
        finally:
            listeners.discard(listener)

    def do_POST(self):
        if not self.trusted() or self.path not in ('/api/action', '/api/area'):
            return self.reply(403, dict(error='Forbidden'))
        try:
            if self.path == '/api/area':
                # The wall's page says where its chart tiles are, which is the part the site window covers.
                told = json.loads(self.rfile.read(min(int(self.headers.get('Content-Length', 0)), 4096)))
                box = {key: float(told[key]) for key in ('left', 'top', 'width', 'height', 'scale')}
                if not (box['width'] > 50 and box['height'] > 50 and 0.5 <= box['scale'] <= 5 and box['left'] >= 0 and box['top'] >= 0):
                    raise ValueError('Not a usable area.')
                area.clear()
                area.update(box)
                return self.reply(200, dict(ok=True))
            act(json.loads(self.rfile.read(min(int(self.headers.get('Content-Length', 0)), 65536))))
            with lock:
                self.reply(200, dict(state, ranges=list(RANGES), limit=MAX_SYMBOLS))
        except (OSError, ValueError, TypeError) as error:
            self.reply(400, dict(error=str(error)))

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stop', action='store_true')
    parser.add_argument('--no-wall', action='store_true', help='Serve the pages without opening the wall window')
    parser.add_argument('--site', action='store_true', help='Run the site window that the wall shows over itself (started by the wall)')
    args = parser.parse_args()
    if args.stop:
        STOP.touch()
        return
    if args.site:
        try:
            run_site()
        except Exception:
            import traceback
            SITE_LOG.write_text(traceback.format_exc(), encoding='utf-8')
            raise
        return
    kernel = c.WinDLL('kernel32', use_last_error=True)
    kernel.CreateMutexW.restype = c.c_void_p
    kernel.CloseHandle.argtypes = [c.c_void_p]
    mutex = kernel.CreateMutexW(None, False, 'Local\\PepsiMarketWall')
    if c.get_last_error() == 183:
        return
    STOP.unlink(missing_ok=True)
    try:
        if STATE.exists():
            saved = json.loads(STATE.read_text(encoding='utf-8'))
            if isinstance(saved.get('symbols'), list) and saved.get('range') in RANGES:
                state.update(saved)
                for entry in state['symbols']:
                    entry.pop('range', None)  # ranges used to be kept per symbol; the wall has one now
                if not saved.get('strip'):
                    # One-time: futures, VIX, yields, gold and oil moved to the strip, and the index funds they
                    # duplicate went with them, leaving room for larger chart tiles.
                    moved = {symbol for symbol, _ in STRIP} - {'BTC-USD'} | {'DIA', 'IWM', 'SOL-USD', 'EURUSD=X'}
                    state['symbols'] = [entry for entry in state['symbols'] if entry['symbol'] not in moved]
                    state['strip'] = True
                    save()
                if not saved.get('dense'):
                    # One-time: the wall grew from 8 large tiles to a dense grid; fill it out.
                    have = {entry['symbol'] for entry in state['symbols']}
                    state['symbols'] += [dict(symbol=symbol, name=name) for symbol, name in DEFAULT if symbol not in have]
                    state['symbols'] = state['symbols'][:MAX_SYMBOLS]
                    state['dense'] = True
                    save()
        server = ThreadingHTTPServer(('127.0.0.1', PORT), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        threading.Thread(target=feed, daemon=True, args=(
            'yahoo', 'wss://streamer.finance.yahoo.com/?version=2',
            lambda symbols: [dict(subscribe=symbols)], read_yahoo, lambda symbol: True, [symbol for symbol, _ in STRIP])).start()
        threading.Thread(target=feed, daemon=True, args=(
            'coinbase', 'wss://ws-feed.exchange.coinbase.com',
            lambda symbols: [dict(type='subscribe', product_ids=[symbol], channels=['ticker']) for symbol in symbols],
            read_coinbase, is_crypto)).start()
        if args.no_wall:
            while not STOP.exists():
                time.sleep(1)
        else:
            show_wall()
        server.shutdown()
        server.server_close()
    except Exception:
        import traceback
        LOG.write_text(traceback.format_exc())
        raise
    if not STOP.exists():
        # The window went away without being asked to (the layout lock ties it to Messenger Dock, and it
        # closes with the dock): start afresh.
        kernel.CloseHandle(mutex)
        subprocess.Popen([sys.executable, str(Path(__file__).resolve())], cwd=BASE)

if __name__ == '__main__':
    main()
