"""Self-hosted market wall: live price tiles with charts on the right monitor, with a local control page."""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import ctypes as c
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
PORT, MAX_SYMBOLS = 8792, 24
# Most candles a tile draws. A stock's day is 78 five-minute bars, so the intraday view shows them unmerged;
# round-the-clock markets (crypto, currencies) have more and are merged down to fit.
DAY_CANDLES, LONG_CANDLES = 96, 60
SESSION_BARS = 78  # one regular stock session (9:30-16:00) of 5-minute bars
ORIGINS = {f'http://localhost:{PORT}', f'http://127.0.0.1:{PORT}'}
AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36'
# Button label -> Yahoo range, sample interval, seconds a fetched series stays fresh.
RANGES = {'1D': ('1d', '5m', 30), '5D': ('5d', '30m', 300), '1M': ('1mo', '90m', 900), '3M': ('3mo', '1d', 3600),
          '6M': ('6mo', '1d', 3600), '1Y': ('1y', '1d', 3600), '2Y': ('2y', '1wk', 6*3600), '5Y': ('5y', '1wk', 6*3600),
          '10Y': ('10y', '1mo', 12*3600), 'MAX': ('max', '1mo', 12*3600)}
DEFAULT = [('SPY', 'S&P 500 ETF'), ('QQQ', 'Nasdaq 100 ETF'), ('NVDA', 'NVIDIA'), ('AAPL', 'Apple'), ('MSFT', 'Microsoft'),
           ('TSLA', 'Tesla'), ('AMZN', 'Amazon'), ('GOOGL', 'Alphabet'), ('META', 'Meta'), ('AMD', 'AMD'),
           ('BTC-USD', 'Bitcoin'), ('ETH-USD', 'Ethereum')]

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
    key, limit = (symbol, span), DAY_CANDLES if span == '1D' else LONG_CANDLES
    held = cache.get(key)
    if held and time.time()-held[0] < fresh:
        return held[1]
    # Crypto trades around the clock and Yahoo starts its "day" at midnight UTC, which would wipe the chart
    # every evening; its day is the last 24 hours instead, fetched from two days of bars. (15-minute bars:
    # Yahoo's two-day 5-minute crypto series has hours of empty bars.)
    rolling = span == '1D' and bool(re.search(r'-(USD|USDT|USDC|EUR|GBP)$', symbol))
    # Everything else's day is the last full session's worth of bars, reaching back into the previous
    # session(s) as needed: before the open it is all of yesterday, at 10 a.m. yesterday's afternoon runs into
    # this morning, after the close it is just today. Five days of bars cover weekends and holidays.
    session = span == '1D' and not rolling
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
            bars = coinbase_day(symbol) or [bar for bar in bars if bar[4] >= time.time()-86400]
        regular = (meta.get('currentTradingPeriod') or {}).get('regular') or {}
        if session:
            bars = bars[-SESSION_BARS:]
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
        start = (meta.get('previousClose') or meta.get('chartPreviousClose')) if session else (bars[0][0] if bars else None)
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
        elif do == 'view' and request.get('view') in ('wall', 'nova'):
            state['view'] = request['view']  # what the window shows: the wall, or Nova's page over it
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
                    return self.reply(200, dict(state, ranges=list(RANGES), limit=MAX_SYMBOLS))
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
        if not self.trusted() or self.path != '/api/action':
            return self.reply(403, dict(error='Forbidden'))
        try:
            act(json.loads(self.rfile.read(min(int(self.headers.get('Content-Length', 0)), 65536))))
            with lock:
                self.reply(200, dict(state, ranges=list(RANGES), limit=MAX_SYMBOLS))
        except (OSError, ValueError, TypeError) as error:
            self.reply(400, dict(error=str(error)))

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
