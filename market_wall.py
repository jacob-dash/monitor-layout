"""Self-hosted market wall: live price tiles with charts on the right monitor, with a local control page."""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import ctypes as c
import ctypes.wintypes
import datetime
from http.server import ThreadingHTTPServer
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
from zoneinfo import ZoneInfo

from deskkit import app, appwindow, net, registry, store, wallwindow, win
from deskkit.localserver import LocalHandler

BASE = Path(__file__).resolve().parent
PAGES = BASE / 'market-wall'
STATE = BASE / 'market-wall-state.json'
STOP = BASE / 'market-wall.stop'
LOG = BASE / 'market-wall-error.log'
SITE_LOG = BASE / 'market-wall-site-error.log'
SITE_DATA = wallwindow.DATA  # the browser profile the walls share, with the site window's sign-in
# The Exodus wallet's starter. The wall's wallet button starts it if need be and lays its window over the chart
# tiles (follow_app, deskkit.appwindow): only the window is moved; nothing in the wallet is read, and its
# data folder is never opened.
EXODUS = Path(os.environ.get('LOCALAPPDATA') or BASE) / 'exodus' / 'Exodus.exe'
OBS = Path(os.environ.get('ProgramW6432') or os.environ.get('ProgramFiles') or BASE) / 'obs-studio' / 'bin' / '64bit' / 'obs64.exe'
# Programs whose own window the wall shows under its strip, each by a button and a view of the same name.
# wide: the window takes the movers' column too (Exodus will not go narrower than about 1230 of its own
# pixels). taskbar: whether it keeps its taskbar button while the wall runs. keys: whether the keyboard is
# handed to it when it comes up (OBS is shown without it, so typing stays with what you were doing).
APPS = {
    'exodus': dict(program=EXODUS, wide=True, taskbar=False, keys=True),
    'obs': dict(program=OBS, wide=False, taskbar=False, keys=False),
}
# The music button: the music site's player in a window of its own over the chart tiles, like the site window
# (run_site), signed in once and kept. It goes on playing behind the charts; its window says what is playing
# once a second (/api/playing), and the wall's button passes play/pause on to it (/api/music).
MUSIC_URL = 'https://music.spherein.space/'
MUSIC_LOG = BASE / 'market-wall-music-error.log'
MUSIC_STALE = 5    # seconds without word from the music window before it counts as not there
MUSIC_WIDTH = 1101  # the player's full layout starts here; narrower, it drops a column and floats its queue
# What the wall may ask -> the player's button (its id). mute comes from Mouse Button 4 (librewolf_mute.exe)
# when the Video Viewer has no sound to mute; pause from the Video Viewer when it starts a video, passed on
# as toggle (play/pause). Both are taken only while a song plays, so pause never starts a stopped song.
MUSIC_ORDERS = {'toggle': 'pp', 'next': 'next', 'prev': 'prev', 'mute': 'mute'}
music = dict(at=0.0, playing=False, title='', artist='', asked=0, do='')  # the window's last word, and the last order
# What the music window reads from its page: the player keeps the browser's media session up to date.
NOW_PLAYING = """(() => {
  const session = navigator.mediaSession, song = session && session.metadata;
  return {playing: !!session && session.playbackState === 'playing', title: song ? song.title : '', artist: song ? song.artist : ''};
})()"""
PRESS_PLAYER = "(() => { const button = document.getElementById(%s); if (button) button.click(); return !!button; })()"
area = {}  # where the chart tiles are inside the wall's window, as its page last reported it (CSS pixels and their scale)
PORT, MAX_SYMBOLS = registry.PORTS['market_wall'], 24
# Most candles a tile draws. Few enough that each is wide enough to read from across the desk: bars are
# merged down to fit, so a stock's day of 78 five-minute bars is drawn as 39 ten-minute candles.
DAY_CANDLES, LONG_CANDLES = 48, 48
SESSION_BARS = 78  # one regular stock session (9:30-16:00) of 5-minute bars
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
side = dict(at=0, breadth=None, sectors=[], movers={}, got={})  # the slower-moving panels, refreshed once a minute
SIDE_STALE = 600  # a panel Yahoo has not refreshed for this long is shown dimmed; got: panel -> when it last was

lock = threading.Lock()
state = dict(version=1, range='1D', dense=True, strip=True, symbols=[dict(symbol=symbol, name=name) for symbol, name in DEFAULT])
cache = {}  # (symbol, range) -> (fetched at, tile data)
pool = ThreadPoolExecutor(max_workers=6)
live = {}  # symbol -> (price, time it traded) from the streaming feeds
listeners = set()  # one queue per open wall page; every tick is pushed to all of them
sockets = {}  # feed name -> its open websocket, closed to make the feed resubscribe
# Finnhub's free stock feed is the backup to Yahoo's unofficial one: it moves a stock only when Yahoo has not
# for FINNHUB_GAP seconds (all of them, if Yahoo's stream is down). The key lives in this PC's app data, never
# in the repo; without it the wall runs on Yahoo alone. The free plan carries at most 50 symbols.
FINNHUB_KEY = Path(os.environ.get('LOCALAPPDATA') or BASE) / 'market-wall' / 'finnhub.key'
FINNHUB_GAP, FINNHUB_MAX = 20, 50
NEW_YORK = ZoneInfo('America/New_York')
yahoo_at = {}  # symbol -> when Yahoo last streamed a regular-session trade for it

fetch = net.get_json  # every feed the wall reads answers in JSON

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

def merge(bars, limit):
    """Merge neighbouring bars so a tile never has to draw more than `limit` candles. A bar is (open, high, low,
    close, time, volume); a candle is the same six as a list: the first bar's open, the highest high, the
    lowest low, the last bar's close, the time the first bar began, and the volume of them all."""
    size = max(1, math.ceil(len(bars)/limit))
    return [[round(group[0][0], 4), round(max(bar[1] for bar in group), 4), round(min(bar[2] for bar in group), 4),
             round(group[-1][3], 4), group[0][4], int(sum(bar[5] for bar in group))]
            for group in (bars[n:n+size] for n in range(0, len(bars), size))]

STEPS = {'5m': 300, '15m': 900, '30m': 1800, '90m': 5400}  # seconds in each intraday bar Yahoo is asked for

def fold_quote(bars, ends, step):
    """Yahoo ends an intraday series with the last quote as a bar of its own: flat, without volume, and stamped
    with the time of the trade rather than the start of a bar. After the close that is the closing print, stamped
    at the end of the session (16:00 for a stock, whose last real bar began at 15:55); while the market trades it
    comes less than a whole bar after the bar it belongs to. It is not a bar: counted as one, a finished stock
    day is 79 bars, and the last 78 of them left out the opening five minutes and shifted every candle. Its price
    is folded into the bar before it. `ends` are the times the sessions in the series end."""
    if len(bars) < 2:
        return bars
    opened, high, low, close, at, volume = bars[-1]
    before = bars[-2]
    if volume or not opened == high == low == close:
        return bars
    if at not in ends and not (step and at-before[4] < step):
        return bars
    return bars[:-2]+[(before[0], max(before[1], close), min(before[2], close), close, before[4], before[5])]

refreshing = set()  # (symbol, range) keys being fetched in the background
refreshing_lock = threading.Lock()
refresher = ThreadPoolExecutor(max_workers=4)

def refresh(symbol, span):
    try:
        series(symbol, span, wait=True)
    finally:
        with refreshing_lock:
            refreshing.discard((symbol, span))

def series(symbol, span, wait=False):
    """Price and candles for one symbol over one range, from Yahoo's chart feed.

    Once a symbol has been fetched, a stale series is answered at once from the last numbers while a fresh one
    is fetched in the background (wait=True fetches in line). A slow Yahoo answer used to hold the whole board
    request, long enough for the status monitor (2.5 s) to call the wall down."""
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
    if held and not wait:
        with refreshing_lock:
            if key not in refreshing:
                refreshing.add(key)
                refresher.submit(refresh, symbol, span)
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
        regular = (meta.get('currentTradingPeriod') or {}).get('regular') or {}
        if rolling:
            since = time.time()-(hours or 24)*3600
            bars = [bar for bar in coinbase_day(symbol) or bars if bar[4] >= since]
        else:
            bars = fold_quote(bars, session_ends(meta), STEPS.get(interval))
        if session:
            bars = bars[-(hours*12 if hours else SESSION_BARS):]
        candles = merge(bars, limit)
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
            # Keep showing the last good numbers, marked stale. The fetch time is left alone, so the next
            # request tries again.
            cache[key] = (held[0], dict(held[1], stale=True))
            return cache[key][1]
        return dict(symbol=symbol, error=str(error)[:120] or 'No data')
    cache[key] = (time.time(), tile)
    return tile

def session_ends(meta):
    """When each session in a chart answer ends (Yahoo lists them for intraday series, a day to a list)."""
    ends = {(meta.get('currentTradingPeriod') or {}).get('regular', {}).get('end')}
    for day in meta.get('tradingPeriods') or []:
        for period in day if isinstance(day, list) else [day]:
            if isinstance(period, dict):
                ends.add(period.get('end'))
    return ends-{None}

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

FEED_HELD = 30  # a connection that lasted this many seconds was a working one
reconnecting = set()  # feeds closed on purpose (resubscribe), to connect again at once

def feed_wait(refused):
    """Seconds before a dropped feed is connected again: two after a connection that worked, then doubling to
    a minute while it keeps being turned away (a key that was withdrawn, a block, no network). Every two
    seconds for ever was 43,000 tries a day at a server that had already said no."""
    return min(60, 2*2**min(refused, 5))

def feed(name, url, subscribe, read, wanted, always=(), headers=None, limit=None):
    """Keep one streaming connection open for the symbols it should carry, reconnecting when it drops."""
    try:
        import websocket
    except ImportError:
        return  # Without the websocket-client package the wall falls back to its periodic refresh.
    refused = 0
    while True:
        with lock:
            symbols = [entry['symbol'] for entry in state['symbols'] if wanted(entry['symbol'])]
        symbols += [symbol for symbol in always if symbol not in symbols]
        symbols = symbols[:limit]
        if symbols:
            def opened(socket, symbols=symbols):
                for message in subscribe(symbols):
                    socket.send(json.dumps(message))
            def received(socket, message):
                try:
                    read(json.loads(message))
                except (ValueError, KeyError, TypeError, IndexError):
                    pass  # Not a price message.
            sockets[name] = websocket.WebSocketApp(url, header=headers or ['User-Agent: '+net.AGENT],
                                                   on_open=opened, on_message=received)
            began = time.monotonic()
            sockets[name].run_forever(ping_interval=30, ping_timeout=10)
            on_purpose = name in reconnecting
            reconnecting.discard(name)
            refused = 0 if on_purpose or time.monotonic()-began >= FEED_HELD else refused+1
        time.sleep(feed_wait(refused))

def read_yahoo(message):
    data = fields(base64.b64decode(message['message']))
    symbol = data[1].decode()
    # Stocks and funds (field 6: 8 and 20) also trade before the open, after the close and overnight, and
    # Yahoo streams those trades too. Field 7 says which session a trade belongs to (1 is the regular one;
    # absent means before the open). Only regular trades count: the wall shows the closing price while the
    # market is closed, the same price its charts and the day's change are drawn from.
    if data.get(6) in (8, 20) and data.get(7, 0) != 1:
        return
    if not is_crypto(symbol) or symbol not in live:  # Coinbase is the faster source for the coins it lists.
        stamp = data.get(3, 0)
        yahoo_at[symbol] = time.time()
        tick(symbol, float(data[2]), (stamp >> 1 ^ -(stamp & 1))/1000 or time.time())  # field 3 is a zigzag-encoded time in ms

def is_stock(symbol):
    """A plain US ticker Finnhub carries (BRK-B on the wall is BRK.B there); not futures, indexes, FX or coins."""
    return bool(re.fullmatch(r'[A-Z]{1,5}(-[A-Z])?', symbol))

def regular_session(at):
    """Whether a time (seconds) falls in the regular US session, 9:30-16:00 New York time on a weekday."""
    now = datetime.datetime.fromtimestamp(at, NEW_YORK)
    return now.weekday() < 5 and (9, 30) <= (now.hour, now.minute) < (16, 0)

def finnhub_subscribe(symbols):
    return [dict(type='subscribe', symbol=symbol.replace('-', '.')) for symbol in symbols]

def read_finnhub(message):
    if message.get('type') != 'trade':
        return  # pings and errors
    now = time.time()
    for trade in message['data']:
        symbol, at = trade['s'].replace('.', '-'), trade['t']/1000
        # Same rule as Yahoo's: only regular-session trades move a stock. And only when Yahoo has gone quiet on it.
        if regular_session(at) and now - yahoo_at.get(symbol, 0) >= FINNHUB_GAP:
            tick(symbol, float(trade['p']), at)

def finnhub_key():
    try:
        return FINNHUB_KEY.read_text(encoding='utf-8').strip() or None
    except OSError:
        return None

def read_coinbase(message):
    if message.get('type') == 'ticker':
        tick(message['product_id'], float(message['price']), time.time())

def is_crypto(symbol):
    return bool(re.fullmatch(r'[A-Z0-9]{2,10}-USD', symbol))

def resubscribe():
    reconnecting.update(sockets)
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
                side['got']['breadth'] = time.time()
            sector = day_moves([symbol for symbol, _ in SECTORS])
            if sector or not side['sectors']:  # an empty answer does not wipe the row
                side['sectors'] = [dict(name=name, change=sector[symbol]) for symbol, name in SECTORS if symbol in sector]
            if sector:
                side['got']['sectors'] = time.time()
        except (OSError, ValueError, KeyError, TypeError):
            pass  # Keep the previous numbers.
        for key, scan, count in SCANS:
            try:
                quotes = fetch(f'https://query1.finance.yahoo.com/v1/finance/screener/predefined/saved?scrIds={scan}&count={count}')['finance']['result'][0]['quotes']
                side['movers'][key] = [dict(symbol=quote['symbol'], name=quote.get('shortName') or '', price=quote.get('regularMarketPrice'),
                                            change=quote.get('regularMarketChangePercent') or 0) for quote in quotes[:count]]
                side['got'][key] = time.time()
            except (OSError, ValueError, KeyError, TypeError, IndexError):
                pass
    strip = []
    for (symbol, label), tile in zip(STRIP, pool.map(lambda entry: with_live(series(entry[0], '1D'), '1D'), STRIP)):
        if 'price' in tile:
            strip.append(dict(symbol=symbol, label=label, price=tile['price'], change=tile['change'], day_start=tile['day_start'], open=tile['open']))
    return dict(strip=strip, breadth=side['breadth'], sectors=side['sectors'], movers=side['movers'], stale=side_stale())

def side_stale(now=None):
    """The side panels whose numbers are older than SIDE_STALE: Yahoo stopped answering for them, and what the
    wall still shows (it keeps the last numbers) must not pass for the market as it is."""
    now = time.time() if now is None else now
    return sorted(panel for panel, at in side['got'].items() if now-at > SIDE_STALE)

def search(query):
    found = fetch('https://query2.finance.yahoo.com/v1/finance/search?newsCount=0&quotesCount=10&q='+urllib.parse.quote_plus(query))
    return [dict(symbol=item['symbol'], name=item.get('shortname') or item.get('longname') or '',
                 kind=(item.get('quoteType') or '').title(), exchange=item.get('exchDisp') or '')
            for item in found.get('quotes', []) if item.get('symbol')]

def save():
    store.save_json(STATE, state)

ending = threading.Event()  # set when the wall is ending, however it ends: follow_app gives the windows back

# Exodus, OBS and the site window cost memory and processor time just sitting behind the charts. Once one has
# not been on the wall for an hour it is closed; its button starts it again. When each last left the wall is
# kept in the state ("shown": view -> time), so a restart of the wall does not reset the hour. One with no
# time kept is counted from the wall's start.
IDLE_CLOSE = 3600
BEGAN = time.time()

def left_view(before):
    """Note when a view stopped being shown. Call with the lock held, after the view has changed."""
    if before and state.get('view') != before:
        state.setdefault('shown', {})[before] = time.time()

def idle(view):
    """Whether this view (an app's, the site or the music) has been off the wall for IDLE_CLOSE or longer.
    The music is never idle while a song plays, and is until its button is first pressed: its window is not
    started with the wall."""
    with lock:
        if state.get('view') == view or (view == 'music' and music_now()['playing']):
            return False
        return time.time() - (state.get('shown') or {}).get(view, 0 if view == 'music' else BEGAN) >= IDLE_CLOSE

def music_now():
    """What the music window last said, for the wall's button: whether it is there, playing, and what. Call
    with the lock held."""
    there = time.time() - music['at'] < MUSIC_STALE
    return dict(open=there, playing=there and music['playing'], title=music['title'] if there else '', artist=music['artist'] if there else '')

def note_music(told):
    """The music window's word, once a second. While a song plays the hour before it is closed does not run."""
    with lock:
        music.update(at=time.time(), playing=told.get('playing') is True,
                     title=str(told.get('title') or '')[:200], artist=str(told.get('artist') or '')[:200])
        if music['playing']:
            state.setdefault('shown', {})['music'] = time.time()

def order_music(do):
    """Play/pause, next or previous, asked of the player from the wall. The music window reads the count of
    such asks with the rest of the state and presses the player's own button."""
    if do not in MUSIC_ORDERS and do != 'pause':
        raise ValueError('Unknown action.')
    with lock:
        if not music_now()['open']:
            raise ValueError('The music player is not open.')
        if do in ('mute', 'pause') and not music_now()['playing']:
            raise ValueError('No song is playing.')
        music['asked'] += 1
        music['do'] = 'toggle' if do == 'pause' else do

def put_away(view, held, was):
    """Close an app that has sat unseen behind the wall for IDLE_CLOSE. Not while OBS is streaming or
    recording, and not while any window of it is out in front of you by your own doing (not laid over the
    wall, not parked off the screen, not minimised). The window laid over the wall (held, with its old
    placement was) gets its place and frame back first, so the app remembers a place on the screen and not
    the parking spot. True when it was asked to close."""
    found = appwindow.windows_of(APPS[view]['program'])
    if not found or (view == 'obs' and obs_doing()):
        return False
    if any(window != held and not appwindow.out_of_sight(window) for window in found):
        return False
    for window in found:
        appwindow.close(window, was if window == held else None)
    return True

def tiles_box(where, tiles):
    """The chart tiles on the screen as (left, top, width, height): `where` is the wall's window, the same
    four, and `tiles` is where its page says the tiles are inside it (its pixels and their scale), kept
    inside the window. Until the page has said, the whole window."""
    if not tiles:
        return where
    scale = tiles['scale']
    left, top = min(round(tiles['left']*scale), where[2]-100), min(round(tiles['top']*scale), where[3]-100)
    return where[0]+left, where[1]+top, min(round(tiles['width']*scale), where[2]-left), min(round(tiles['height']*scale), where[3]-top)

def under_strip(where, tiles):
    """Everything in the wall's window under its strip: the chart tiles and the movers beside them. Exodus
    will not be made narrower than about 1230 of its own pixels (1844 on this monitor), which is wider than
    the tiles alone, so its window takes the movers' column as well."""
    left, top, _, height = tiles_box(where, tiles)
    return left, top, where[0]+where[2]-left, height

OBS_LOGS = Path(os.environ.get('APPDATA') or BASE) / 'obs-studio' / 'logs'
obs_read = dict(at=0.0, log=None, doing=[])  # the last look at OBS's log, and its lock
obs_lock = threading.Lock()

def obs_said(text):
    """What OBS is doing ("streaming", "recording") by the end of this text of its log: it writes a line
    when each starts and stops, and when it shuts down."""
    doing = set()
    for what, turn in re.findall(r'==== (Streaming|Recording|Shutting) (Start|Stop|down) =', text):
        if what == 'Shutting':
            doing.clear()
        else:
            (doing.add if turn == 'Start' else doing.discard)(what.lower())
    return sorted(doing)

def obs_doing():
    """Whether OBS is streaming or recording right now, for its button on the wall to say so: read from the
    newest of OBS's own logs, looked at no more than once a second and read again only when it has grown.
    Nothing while OBS has no window (a log that ends mid-stream after a crash says nothing true)."""
    with obs_lock:
        if time.monotonic()-obs_read['at'] < 1:
            return obs_read['doing']
        obs_read['at'] = time.monotonic()
        try:
            newest = max(OBS_LOGS.glob('*.txt'), default=None) if appwindow.windows_of(OBS) else None  # named by when they began
            log = (newest, newest.stat().st_size) if newest else None
            if log != obs_read['log']:
                obs_read.update(log=log, doing=obs_said(newest.read_text('utf-8', 'ignore')) if newest else [])
        except OSError:
            obs_read.update(log=None, doing=[])
        return obs_read['doing']

def follow_app(view):
    """Report placement-thread failures instead of silently losing an app button."""
    try:
        _follow_app(view)
    except Exception:
        app.record_crash(LOG)
        raise


def _follow_app(view):
    """While the wall's view is this app's (APPS), keep its window laid exactly over its place under the
    strip, without its title bar and borders and above the wall, the way the site window is; the strip, with
    the button that brings the charts back, stays in view. When the view changes (or the wall stops) the
    window is parked out of sight at its current size. Its original placement is restored when the wall
    stops. It steps off the screen while a black-out cover is
    on. Only the window is moved: nothing in it is read. If the app has had no window for a minute (it was
    closed), the view goes back to the charts.
    An app marked taskbar=False has no button on the taskbar while the wall runs, shown or minimised: its
    button on the wall is how it is reached. The taskbar button is put back when the wall ends."""
    program, place, hidden = APPS[view]['program'], under_strip if APPS[view]['wide'] else tiles_box, not APPS[view]['taskbar']
    held = was = known = least = None   # least: the smallest height the held window will take, once seen
    missing, front, turn = 0, False, 0
    while not ending.wait(0.25):
        with lock:
            showing = state.get('view') == view
        turn += 1
        if not showing and turn % 8 == 0 and idle(view) and put_away(view, held, was):
            held = was = known = None
            front = False
            with lock:
                state.setdefault('shown', {})[view] = time.time()  # asked once; if it stays open, ask again in an hour
            continue
        if not (showing or held or (hidden and turn % 8 == 0)):
            continue  # nothing to place: a look every two seconds is enough to keep the taskbar button away
        found = appwindow.windows_of(program)
        window = held if held in found else found[0] if found else None
        if hidden and window and (window != known or turn % 8 == 0):
            appwindow.taskbar_button(window, False)  # again now and then: Windows puts it back when the window is shown
        known = window
        if held and held != window:
            held = was = None  # that window has closed; there is nothing to give back
        if not showing:
            if held:
                appwindow.step_aside(held)
                front = False
            missing = 0
            continue
        if not window:
            missing += 1
            if missing > 240:
                with lock:
                    if state.get('view') == view:
                        state['view'] = 'wall'
                        left_view(view)
                        state['version'] += 1
                        save()
            continue
        missing = 0
        if held != window:
            held, was, front, least = window, appwindow.placement(window), False, None
        where = appwindow.outline(appwindow.titled(registry.TITLES['market_wall']))
        if not (where and area):
            continue  # the wall's window is not up yet, or its page has not said where the tiles are
        box = place(where, dict(area))
        # A window that will not be made as short as the box (Exodus has a smallest size of its own) is not cut
        # at the wall's foot: some apps paint past a cut, over whatever is below the wall (Messenger Dock). It
        # is moved up instead, over the wall's own strip, so it ends where the wall ends.
        bottom = where[1]+where[3]
        if least and least > box[3]:
            box = (box[0], max(where[1], bottom-least), box[2], least)
        if win.cover_on('Market Wall'):
            appwindow.step_aside(window)
        elif appwindow.lay_over(window, box) and not front:
            # The keyboard goes to it once, when it comes up, unless the app is one that should not take it.
            front = not APPS[view]['keys'] or appwindow.bring_forward(window) or True
        now = appwindow.outline(window)
        if now and now[1] > -30000 and now[1]+now[3] > bottom and now[3] > box[3]:
            least = now[3]  # it would not shrink: placed by its own height from the next look on
        if least and area.get('scale'):
            # The room it leaves above itself, in the page's pixels: the thin strip (compact, wall.js) is made
            # exactly that tall, so the app is not moved up over it and the strip's words are not cut through.
            # Kept in the state, so a restart of the wall starts at the right height.
            fits = max(0, min(where[3]-least, where[3]) / area['scale'])
            with lock:
                if abs((state.get('room') or {}).get(view, -1) - fits) > 0.5:
                    state.setdefault('room', {})[view] = round(fits, 1)
                    save()
    if held:
        appwindow.let_go(held, was)
    if hidden and known:
        appwindow.taskbar_button(known, True)

# The mouse button that mutes the Video Viewer (bin\librewolf_mute.exe, Mouse Button 4) is also the calling
# tool's call button: while the site is the view on the wall, a press asks here (/api/call) and the site window,
# which reads the count of such asks with the rest of the state, presses the page's own button and says
# whether there was one to press (/api/called). The mouse helper waits for that answer: with no button to
# press (the page is elsewhere) the press mutes the video as it always did.
# The buttons a press looks for, first found first, and what the mouse helper is told was done. A '#name' is the
# button's element id (the CRM's Call, crm.spherein.space's Leads screen, is #call-btn: renaming it there breaks
# this); anything else is the button's words on the page, whatever their case. The CRM has no hang-up of its own
# (the call is on the phone, through BlueDial): while it is on a call its Call is disabled, nothing is pressed and
# the press mutes the video as usual. The words are for any other calling tool: during a call it hangs up,
# otherwise it calls.
CALL_BUTTONS = (('#call-btn', 'call'), ('Hang up', 'hangup'), ('Call now', 'call'))
CALL_LOG = BASE / 'market-wall-call.log'  # one line per press: what the page had, and whether it was pressed
# Returns what it found as well as whether it pressed, so a press that only muted can be told apart from one
# that never reached the page. With click false (a dry run) it looks and presses nothing.
# The button is matched by any of the names it can go by (its aria-label, its visible text, all of its text),
# in the page and in any open shadow roots, so an icon or a hidden hint beside the words does not hide it.
PRESS_CALL = """((click) => {
  const wanted = %s;
  const tidy = text => (text || '').replace(/\\s+/g, ' ').trim().toLowerCase();
  const all = [];
  const walk = root => root.querySelectorAll('*').forEach(one => {
    if (one.matches('button, [role="button"], a, input[type="button"], input[type="submit"]')) all.push(one);
    if (one.shadowRoot) walk(one.shadowRoot);
  });
  walk(document);
  const names = one => [one.getAttribute('aria-label'), one.innerText, one.textContent, one.value, one.title].map(tidy);
  const usable = one => !one.disabled && one.getAttribute('aria-disabled') !== 'true' && one.getClientRects().length;
  let found = 0, button = null, action = null;
  for (const [words, doing] of wanted) {
    const named = all.filter(one => words.startsWith('#') ? one.id === words.slice(1) : names(one).includes(words));
    found += named.length;
    button = named.find(usable);
    if (button) { action = doing; break; }
  }
  if (button && click) button.click();
  const near = all.filter(one => names(one).some(name => name.includes('call') || name.includes('hang'))).slice(0, 8)
    .map(one => ({tag: one.tagName.toLowerCase(), names: [...new Set(names(one).filter(Boolean))].map(n => n.slice(0, 60))}));
  return {pressed: !!(button && click), action, found, usable: !!button, page: location.href,
          frames: document.querySelectorAll('iframe').length, ready: document.readyState,
          buttons: all.length, near: found ? undefined : near};
})(%%s)""" % json.dumps([[words if words.startswith('#') else words.lower(), doing] for words, doing in CALL_BUTTONS])
CALL_WAIT = 1.5  # seconds the wall waits for the site window's answer; the window looks four times a second
# The site window only covers the chart tiles, about 1080 CSS pixels wide, where a web app lays itself out as
# for a small laptop or tablet (names cut short, headers wrapped). It is zoomed out until its page is at least
# this wide, the layout it has in a full-width browser. A site that lays itself out well at the tiles' own width
# (the CRM does) is given a smaller "width" on the control page and is then shown at full size; never zoomed in.
SITE_WIDTH = 1440
SITE_WIDTHS = (600, 2560)  # the layout widths the control page takes
# Parked off the screen, the site is only told to use less memory once it has been out of sight this long, so a
# quick swap back to it is not slowed by paged-out memory.
SITE_THRIFTY_AFTER = 300
calls = dict(asked=0, answered=0, pressed=False, at=0.0, dry=False, seen=None)
call_heard = threading.Condition()

def ask_call(wait=CALL_WAIT, dry=False):
    """Have the site window press its call button, and say whether it did (with dry, only look). Only while
    the site is what the wall shows and no black-out cover is over it: a lead you cannot see is not rung.
    Returns (pressed, what the page reported, or None with no answer)."""
    with lock:
        showing = state.get('view') == 'site'
    if not showing or win.cover_on(registry.TITLES['market_wall']):
        return False, None
    with call_heard:
        calls['asked'] += 1
        mine, calls['at'], calls['dry'] = calls['asked'], time.monotonic(), bool(dry)
        call_heard.wait_for(lambda: calls['answered'] >= mine, wait)
        if calls['answered'] != mine:
            return False, None
        return calls['pressed'], calls['seen']

def note_call(text):
    """A dated line in CALL_LOG, which is emptied once it passes 100 KB."""
    try:
        if CALL_LOG.exists() and CALL_LOG.stat().st_size > 100_000:
            CALL_LOG.write_text('', encoding='utf-8')
        with CALL_LOG.open('a', encoding='utf-8') as log:
            log.write(time.strftime('%Y-%m-%d %H:%M:%S ') + text + '\n')
    except OSError:
        pass

def call_answered(number, pressed, seen=None):
    """The site window's word on ask number so-and-so: whether its page had the button and it was pressed."""
    with call_heard:
        if number > calls['answered']:
            calls['answered'], calls['pressed'], calls['seen'] = number, bool(pressed), seen
            call_heard.notify_all()

# The windows the wall shows over its tiles that are programs of their own (this script with --site or --music).
WINDOWS = {
    'site': dict(mutex=registry.MUTEX['market_wall_site'], title=registry.TITLES['market_wall_site'], log=SITE_LOG),
    'music': dict(mutex=registry.MUTEX['market_wall_music'], title=registry.TITLES['market_wall_music'], log=MUSIC_LOG),
}
started = {}  # kind -> when its program was last started
def ensure_site():
    """Start the site window's own program (this script with --site) while a site is set, it is not running, and it
    has been on the wall within the last IDLE_CLOSE (or is asked for now). The music window (--music) the same,
    and also while a song plays."""
    for kind in WINDOWS:
        with lock:
            wanted = kind == 'music' or bool((state.get('site') or {}).get('url'))
        if wanted and not idle(kind) and time.time()-started.get(kind, 0) > 5 and not app.running(WINDOWS[kind]['mutex']):
            started[kind] = time.time()
            subprocess.Popen([sys.executable, str(Path(__file__).resolve()), '--'+kind], cwd=BASE)

def run_site(kind='site'):
    """--music: the music site's player, kept the same way as the site below, with these differences: it is not
    given the microphone, the mouse's call button means nothing to it, it tells the wall what is playing once a
    second and presses the player's buttons when the wall asks, and it is neither closed nor told to save
    memory while a song plays.
    --site: one web site (a work tool, say) as a borderless window of its own, laid exactly over the wall's
    chart tiles while the wall's view is "site" and parked off the screen otherwise, so it stays signed in and
    goes on working (a call, a notification sound) while the charts are showing. Only the candles are covered:
    the strip above them, with the button that swaps the two, and the movers beside them stay in view. It is a
    separate program with a browser profile of its own (SITE_DATA): nothing to do with Edge, so Edge never
    opens a tab in it, and its sign-in is kept between starts. Which site, whether it is showing and where the
    tiles are is read from the wall's own server four times a second. A restart of the wall does not touch it:
    a call in it goes on, and it only steps off the screen until the wall answers again. It leaves when the
    site is removed, or when the wall has been gone for half a minute."""
    player = kind == 'music'
    mutex = app.single_instance(WINDOWS[kind]['mutex'])
    if not mutex:
        return
    def wanted():
        # By number, not "localhost": that name is tried as IPv6 first, which the wall does not listen on, and
        # every ask then takes two seconds instead of a hundredth of one.
        with urllib.request.urlopen(f'http://127.0.0.1:{PORT}/api/state', timeout=3) as reply:
            saved = json.load(reply)
        # Asleep (unseen for an hour), the site counts as unset: the window closes, and the wall starts it
        # again when its button is pressed.
        if player:
            awake, url = saved.get('music_awake', True), saved.get('music_url') or ''
        else:
            awake, url = saved.get('site_awake', True), (saved.get('site') or {}).get('url') or ''
        return awake and url or '', saved.get('view') == kind, saved.get('area') or {}, saved
    def tell(path, body):
        try:
            urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{PORT}{path}', json.dumps(body).encode()), timeout=3).close()
        except (OSError, ValueError):
            pass  # the wall is restarting; it hears the next one
    try:
        address, _, _, saved = wanted()
        heard = saved.get('music_ask' if player else 'call', 0)  # asks made before now are not for this window
    except (OSError, ValueError):
        return
    if not address:
        return
    # A calling tool needs the microphone: allow it without a prompt at every start, and sound without a click.
    # The browser itself is the one the walls share (wallwindow.shared_browser), with the site's own sign-in.
    browser = wallwindow.shared_browser()
    import webview
    webview.settings['OPEN_EXTERNAL_LINKS_IN_BROWSER'] = False  # sign-in pages and links stay in this window
    # Not titled "Market Wall": the layout lock and the black-out keys find the wall by that title.
    site = webview.create_window(WINDOWS[kind]['title'], address, frameless=True, easy_drag=False, on_top=True,
                                 x=-20000, y=-20000, width=1280, height=720, background_color='#1b1a18')
    user, rect = c.windll.user32, c.wintypes.RECT
    user.FindWindowW.restype = c.c_void_p
    user.FindWindowW.argtypes = [c.c_wchar_p, c.c_wchar_p]
    user.GetWindowRect.argtypes = [c.c_void_p, c.POINTER(rect)]
    user.SetWindowPos.argtypes = [c.c_void_p, c.c_void_p, c.c_int, c.c_int, c.c_int, c.c_int, c.c_uint]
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
    def press_call(number, dry, age):
        """Press the page's call button for ask number so-and-so (with dry, only look), and tell the wall
        whether there was one."""
        began = time.monotonic()
        seen = wallwindow.run_script(site, PRESS_CALL % ('false' if dry else 'true'))  # None while the page is between loads
        pressed = isinstance(seen, dict) and seen.get('pressed') is True
        note_call(f'ask {number}{" (dry run)" if dry else ""}: heard {age:.2f}s after the press, '
                               f'page answered in {time.monotonic()-began:.2f}s: {json.dumps(seen)}')
        try:
            told = urllib.request.Request(f'http://127.0.0.1:{PORT}/api/called', json.dumps(dict(number=number, pressed=pressed, seen=seen)).encode())
            urllib.request.urlopen(told, timeout=3).close()
        except (OSError, ValueError):
            pass  # the wall stops waiting by itself
    def follow():
        nonlocal address, heard
        placed, dressed, quiet, again, noted, thrifty, zoomed, parked = None, False, 0, 0, '', None, None, time.time()
        turn, playing = 0, False
        while quiet < 120:
            time.sleep(0.25)
            try:
                now, showing, tiles, saved = wanted()
                quiet = 0
            except (OSError, ValueError):
                quiet += 1
                if quiet == 4 and wallwindow.handle(site):
                    # The wall has stopped answering (it is restarting, or gone): nothing to lie over.
                    user.SetWindowPos(wallwindow.handle(site), None, -32000, -32000, 0, 0, 0x0001 | 0x0004 | 0x0010)
                    placed = None
                continue
            turn += 1
            if player and turn % 4 == 0:
                seen = wallwindow.run_script(site, NOW_PLAYING, 1000)  # None while the page is between loads
                seen = seen if isinstance(seen, dict) else {}
                playing = seen.get('playing') is True
                tell('/api/playing', seen)
            if not now:
                if playing:
                    continue  # a wall that has just restarted has not heard yet that a song is playing
                break
            asked = saved.get('music_ask' if player else 'call', 0)
            if player and asked != heard:
                if asked > heard and saved.get('music_do') in MUSIC_ORDERS:
                    wallwindow.run_script(site, PRESS_PLAYER % json.dumps(MUSIC_ORDERS[saved['music_do']]), 1000)
                heard = asked
            if asked != heard:
                age, dry = saved.get('call_age', CALL_WAIT), saved.get('call_dry', False)
                # Fewer: the wall has started afresh and counts from nothing. An ask the wall has stopped waiting
                # on is let go: the mouse button has muted the video by then, and must not also ring someone.
                if asked > heard and showing and age < CALL_WAIT-0.5:
                    press_call(asked, dry, age)
                elif asked > heard:
                    note_call(f'ask {asked} let go: {"heard " + format(age, ".2f") + "s after the press, too late" if showing else "the site was not showing"}')
                heard = asked
            if now != address:
                address = now
                site.load_url(address)
            page, wall = wallwindow.handle(site), appwindow.titled(registry.TITLES['market_wall'])
            if not page:
                continue
            if player:
                pass  # the music asks leave for nothing
            elif granted != [address]:
                try:
                    from System import Func, Type
                    site.native.Invoke(Func[Type](grant))
                except Exception as error:
                    problem = f'{type(error).__name__}: {error}'  # usually only that the window is not up yet
                    if problem != noted:
                        noted = problem
                        app.record_crash(SITE_LOG, 'Could not set permissions yet: ' + problem + '\n')
                if granted == [address]:
                    again = time.time()+1.5  # once the first load has settled
            elif again and time.time() > again:
                again = 0
                site.load_url(address)
            if not dressed:
                wallwindow.as_tool_window(page)  # no taskbar button, like the wall itself
                wallwindow.square(page)
                dressed = True
            where = rect()
            if not (wall and user.GetWindowRect(wall, c.byref(where))):
                continue
            box = tiles_box((where.left, where.top, where.right-where.left, where.bottom-where.top), tiles)  # only the chart tiles
            # The black-out keys (End for the wall, Page Down for every monitor) must cover this window too: it
            # steps off the screen while they are on.
            place = (showing and not win.cover_on('Market Wall'), box)
            if place != placed:
                placed = place
                left, top, width, height = box
                if place[0]:
                    user.SetWindowPos(page, c.c_void_p(-1), left, top, width, height, 0x0010 | 0x0040)  # topmost, shown, focus left alone
                else:
                    # Parked at the same size, so the page inside does not lay itself out again at every swap.
                    user.SetWindowPos(page, None, -32000, -32000, width, height, 0x0004 | 0x0010)
            if place[0]:
                parked = None
            elif parked is None:
                parked = time.time()
            # Parked for a while, the site is told to keep as little in memory as it can; shown, it goes back to normal.
            low = parked is not None and time.time()-parked > SITE_THRIFTY_AFTER and not playing
            if thrifty != low and wallwindow.economise(site, low):
                thrifty = low
            # Zoomed out to a desktop-width layout (tiles are in the wall's CSS pixels, the same scale as the site's).
            # Rounded down, so the page is never left a few pixels short of the width it needs.
            wide = MUSIC_WIDTH if player else (saved.get('site') or {}).get('width') or SITE_WIDTH
            want = math.floor(min(1.0, tiles['width']/wide)*100)/100 if tiles.get('width') else 1.0
            if want != zoomed and wallwindow.zoom(site, want):
                zoomed = want
            wallwindow.fill(site)
        try:
            site.destroy()
        except Exception:
            pass
    webview.start(follow, **browser)
    app.release(mutex)

def show_wall():
    """The wall as a borderless window of its own (WebView2 through pywebview): no title bar to hide,
    so its tiles can sit flush against the panels around it. Runs until the window closes."""
    # Nova's page, shown inside the wall, listens and speaks: let it use the microphone without a prompt at
    # every start, and play sound without waiting for a click.
    # The browser is shared with the stream wall and the site window (wallwindow.shared_browser).
    browser = wallwindow.shared_browser()
    import webview
    window = webview.create_window(registry.TITLES['market_wall'], f'http://localhost:{PORT}/wall', frameless=True, easy_drag=False,
                                   x=-2160, y=0, width=1280, height=720, background_color='#1b1a18')
    def until_stopped():
        while not STOP.exists():
            time.sleep(1)
            wallwindow.fill(window)
            ensure_site()
        window.destroy()
    # The layout lock (screen_layout.py watch) moves this window into its saved tile.
    webview.start(until_stopped, **browser)

def act(request):
    """Apply one change from the control page."""
    do = request.get('do')
    if do == 'open':
        return  # The wall window lives and dies with this program; nothing to open.
    if do in APPS and not appwindow.windows_of(APPS[do]['program']):
        appwindow.show_or_start(APPS[do]['program'])  # its button on the wall: the app is started; follow_app places its window when it is up
    with lock:
        symbols, before = state['symbols'], state.get('view')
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
        elif do in APPS:
            state['view'] = do  # that app's window over the chart tiles
        elif do == 'view' and request.get('view') in ('wall', 'nova', 'site', 'music', *APPS):
            if request['view'] == 'site' and not (state.get('site') or {}).get('url'):
                raise ValueError('No site is set. Add its address on the control page.')
            state['view'] = request['view']  # what the window shows: the wall, Nova's page over it, or the site window over it
        elif do == 'site':
            # The web site behind the small button beside Nova. An empty address takes the button away.
            url, name = str(request.get('url', '')).strip(), str(request.get('name', '')).strip()[:20] or 'Site'
            if url and not re.fullmatch(r'https?://[^\s"<>]{3,500}', url):
                raise ValueError('The address has to start with https:// or http://')
            width = request.get('width') or None  # the layout width the page is zoomed out to; none: SITE_WIDTH
            if width is not None:
                try:
                    width = int(width)
                except (TypeError, ValueError):
                    width = 0
                if not SITE_WIDTHS[0] <= width <= SITE_WIDTHS[1]:
                    raise ValueError(f'The layout width is a number of pixels from {SITE_WIDTHS[0]} to {SITE_WIDTHS[1]}, or empty.')
            state['site'] = dict(name=name, url=url, **(dict(width=width) if width else {}))
            if not url and state.get('view') == 'site':
                state['view'] = 'wall'
        else:
            raise ValueError('Unknown action.')
        left_view(before)
        state['version'] += 1
        save()
    if do in ('add', 'remove'):
        resubscribe()

class Handler(LocalHandler):
    port, pages = PORT, PAGES

    def do_GET(self):
        if not self.trusted():
            return self.reply(403, dict(error='Forbidden'))
        url = urllib.parse.urlparse(self.path)
        try:
            if self.serve_page(url.path):
                return
            if url.path == '/api/board':
                return self.reply(200, board(urllib.parse.parse_qs(url.query).get('peek', [''])[0]))
            if url.path == '/api/extras':
                return self.reply(200, extras())
            if url.path == '/api/stream':
                return self.stream()
            if url.path == '/api/state':
                with lock:
                    reply = dict(state, ranges=list(RANGES), limit=MAX_SYMBOLS, area=dict(area), obs=obs_doing(), call=calls['asked'], call_age=time.monotonic()-calls['at'], call_dry=calls['dry'],
                                 music=music_now(), music_url=MUSIC_URL, music_ask=music['asked'], music_do=music['do'])
                return self.reply(200, dict(reply, site_awake=not idle('site'), music_awake=not idle('music')))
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
        if not self.trusted() or self.path not in ('/api/action', '/api/area', '/api/call', '/api/called', '/api/playing', '/api/music'):
            return self.reply(403, dict(error='Forbidden'))
        try:
            if self.path == '/api/playing':
                note_music(self.body(4096))
                return self.reply(200, dict(ok=True))
            if self.path == '/api/music':
                order_music(self.body(4096).get('do'))
                return self.reply(200, dict(ok=True))
            if self.path == '/api/call':
                asked = self.body(4096) if int(self.headers.get('Content-Length', 0)) else {}
                pressed, seen = ask_call(dry=bool(asked.get('dry')))
                if seen is None:
                    note_call('a press got no answer from the site window' if state.get('view') == 'site' else
                              f'a press while the wall shows "{state.get("view")}": the video is muted instead')
                # action: "hangup" or "call" when pressed. Either way the mouse helper leaves the video's sound
                # alone; only a press that pressed nothing mutes it.
                return self.reply(200, dict(called=pressed, action=(seen or {}).get('action') if pressed else None, seen=seen))
            if self.path == '/api/called':
                told = self.body(4096)
                call_answered(int(told['number']), told.get('pressed'), told.get('seen'))
                return self.reply(200, dict(ok=True))
            if self.path == '/api/area':
                # The wall's page says where its chart tiles are, which is the part the site window covers.
                told = self.body(4096)
                box = {key: float(told[key]) for key in ('left', 'top', 'width', 'height', 'scale')}
                if not (box['width'] > 50 and box['height'] > 50 and 0.5 <= box['scale'] <= 5 and box['left'] >= 0 and box['top'] >= 0):
                    raise ValueError('Not a usable area.')
                area.clear()
                area.update(box)
                return self.reply(200, dict(ok=True))
            act(self.body())
            with lock:
                self.reply(200, dict(state, ranges=list(RANGES), limit=MAX_SYMBOLS))
        except (OSError, ValueError, TypeError, KeyError) as error:
            self.reply(400, dict(error=str(error)))

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stop', action='store_true')
    parser.add_argument('--no-wall', action='store_true', help='Serve the pages without opening the wall window')
    parser.add_argument('--site', action='store_true', help='Run the site window that the wall shows over itself (started by the wall)')
    parser.add_argument('--music', action='store_true', help='Run the music window that the wall shows over itself (started by the wall)')
    args = parser.parse_args()
    if args.stop:
        STOP.touch()
        return
    if args.site or args.music:
        kind = 'music' if args.music else 'site'
        try:
            run_site(kind)
        except Exception:
            app.record_crash(WINDOWS[kind]['log'])
            raise
        return
    mutex = app.single_instance(registry.MUTEX['market_wall'])
    if not mutex:
        return
    STOP.unlink(missing_ok=True)
    followers = [threading.Thread(target=follow_app, args=(view,), daemon=True) for view in APPS]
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
        for follower in followers:
            follower.start()
        threading.Thread(target=feed, daemon=True, args=(
            'yahoo', 'wss://streamer.finance.yahoo.com/?version=2',
            lambda symbols: [dict(subscribe=symbols)], read_yahoo, lambda symbol: True, [symbol for symbol, _ in STRIP],
            ['User-Agent: '+net.AGENT, 'Origin: https://finance.yahoo.com'])).start()
        key = finnhub_key()
        if key:
            threading.Thread(target=feed, daemon=True, args=(
                'finnhub', 'wss://ws.finnhub.io?token='+urllib.parse.quote(key),
                finnhub_subscribe, read_finnhub, is_stock), kwargs=dict(limit=FINNHUB_MAX)).start()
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
        app.record_crash(LOG)
        raise
    finally:
        ending.set()
        for follower in followers:
            if follower.is_alive():
                follower.join(5)  # the app windows are given back before the wall ends
    if not STOP.exists():
        # The window went away without being asked to (the layout lock ties it to Messenger Dock, and it
        # closes with the dock): start afresh.
        app.release(mutex)
        subprocess.Popen([sys.executable, str(Path(__file__).resolve())], cwd=BASE)

if __name__ == '__main__':
    main()
