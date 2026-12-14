"""The Market Wall's own logic: run with  python -m unittest discover tests  from the Pepsi folder. Nothing
here reaches the network or the running wall, and the saved state file is never touched."""
import copy
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import market_wall as wall  # noqa: E402


def bar(n, price=100.0, volume=10):
    """One five-minute bar: open, high, low, close, time, volume."""
    return (price, price+1, price-1, price+0.5, n*300, volume)


class Merging(unittest.TestCase):
    def test_few_bars_are_left_alone(self):
        self.assertEqual(len(wall.merge([bar(n) for n in range(30)], 48)), 30)

    def test_a_stock_day_becomes_ten_minute_candles(self):
        candles = wall.merge([bar(n) for n in range(78)], 48)
        self.assertEqual(len(candles), 39)
        self.assertEqual(candles[1][4]-candles[0][4], 600)

    def test_never_more_than_the_limit(self):
        for count in (1, 47, 48, 49, 144, 288, 1379):
            self.assertLessEqual(len(wall.merge([bar(n) for n in range(count)], 48)), 48)

    def test_a_candle_is_the_sum_of_its_bars(self):
        bars = [(10, 12, 9, 11, 0, 5), (11, 15, 10, 14, 300, 7), (14, 14.5, 8, 9, 600, 1)]
        self.assertEqual(wall.merge(bars, 1), [[10, 15, 8, 9, 0, 13]])

    def test_no_bars_no_candles(self):
        self.assertEqual(wall.merge([], 48), [])


class Ranges(unittest.TestCase):
    def test_hour_ranges_come_first_and_are_known(self):
        self.assertEqual(list(wall.RANGES)[:3], ['6H', '12H', '1D'])
        self.assertEqual(wall.HOURS, {'6H': 6, '12H': 12})

    def test_every_range_names_a_yahoo_period_an_interval_and_a_freshness(self):
        for period, interval, fresh in wall.RANGES.values():
            self.assertIsInstance(period, str)
            self.assertIsInstance(interval, str)
            self.assertGreater(fresh, 0)


class Actions(unittest.TestCase):
    """act() changes the wall's state and saves it; here it works on a copy and saves to a throwaway file."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        kept = (wall.STATE, copy.deepcopy(wall.state), wall.resubscribe, dict(wall.music))
        self.addCleanup(lambda: (setattr(wall, 'STATE', kept[0]), wall.state.clear(), wall.state.update(kept[1]),
                                 setattr(wall, 'resubscribe', kept[2]), wall.music.update(kept[3])))
        wall.STATE = Path(folder.name) / 'state.json'
        wall.resubscribe = lambda: None
        wall.state.clear()
        wall.state.update(version=1, range='1D', symbols=[dict(symbol='SPY', name='S&P 500 ETF')])

    def test_add_and_remove(self):
        wall.act(dict(do='add', symbol=' nvda ', name='NVIDIA'))
        self.assertEqual([entry['symbol'] for entry in wall.state['symbols']], ['SPY', 'NVDA'])
        wall.act(dict(do='remove', symbol='SPY'))
        self.assertEqual([entry['symbol'] for entry in wall.state['symbols']], ['NVDA'])
        self.assertEqual(wall.state['version'], 3)
        self.assertTrue(wall.STATE.exists())

    def test_a_symbol_is_not_added_twice_nor_when_it_is_not_one(self):
        for request in (dict(do='add', symbol='SPY'), dict(do='add', symbol='not a symbol!'), dict(do='nonsense')):
            with self.assertRaises(ValueError):
                wall.act(request)
        self.assertEqual(wall.state['version'], 1)

    def test_the_wall_holds_only_so_many(self):
        wall.state['symbols'] = [dict(symbol=f'S{n}', name='') for n in range(wall.MAX_SYMBOLS)]
        with self.assertRaises(ValueError):
            wall.act(dict(do='add', symbol='ONEMORE'))

    def test_range(self):
        wall.act(dict(do='range', range='12H'))
        self.assertEqual(wall.state['range'], '12H')
        with self.assertRaises(ValueError):
            wall.act(dict(do='range', range='3H'))

    def test_the_site_needs_a_web_address(self):
        with self.assertRaises(ValueError):
            wall.act(dict(do='site', name='Work', url='javascript:alert(1)'))
        with self.assertRaises(ValueError):
            wall.act(dict(do='view', view='site'))  # none set yet
        wall.act(dict(do='site', name='Work', url='https://example.com/calls'))
        wall.act(dict(do='view', view='site'))
        self.assertEqual(wall.state['view'], 'site')

    def test_the_site_can_have_a_layout_width(self):
        wall.act(dict(do='site', name='CRM', url='https://crm.example.com/#leads', width='1200'))
        self.assertEqual(wall.state['site'], dict(name='CRM', url='https://crm.example.com/#leads', width=1200))
        for wrong in ('wide', 100, 5000, -1200):
            with self.assertRaises(ValueError):
                wall.act(dict(do='site', name='CRM', url='https://crm.example.com/', width=wrong))
        self.assertEqual(wall.state['site']['width'], 1200)  # a refused change keeps what was there
        wall.act(dict(do='site', name='CRM', url='https://crm.example.com/', width=None))
        self.assertNotIn('width', wall.state['site'])  # empty: the default zoom-out to SITE_WIDTH
        wall.act(dict(do='site', name='CRM', url='https://crm.example.com/', width=''))
        self.assertNotIn('width', wall.state['site'])

    def test_the_wallet_button_starts_exodus_only_when_it_has_no_window(self):
        asked, kept = [], (wall.appwindow.show_or_start, wall.appwindow.windows_of)
        self.addCleanup(lambda: (setattr(wall.appwindow, 'show_or_start', kept[0]), setattr(wall.appwindow, 'windows_of', kept[1])))
        wall.appwindow.show_or_start = asked.append
        wall.appwindow.windows_of = lambda program: [1]
        wall.act(dict(do='exodus'))
        self.assertEqual((asked, wall.state['view']), ([], 'exodus'))
        wall.act(dict(do='view', view='wall'))
        wall.appwindow.windows_of = lambda program: []
        wall.act(dict(do='exodus'))
        self.assertEqual((asked, wall.state['view']), ([wall.EXODUS], 'exodus'))
        self.assertEqual(wall.EXODUS.name, 'Exodus.exe')

    def test_the_obs_button_works_the_same_way_and_keeps_the_keyboard_where_it_was(self):
        asked, kept = [], (wall.appwindow.show_or_start, wall.appwindow.windows_of)
        self.addCleanup(lambda: (setattr(wall.appwindow, 'show_or_start', kept[0]), setattr(wall.appwindow, 'windows_of', kept[1])))
        wall.appwindow.show_or_start = asked.append
        wall.appwindow.windows_of = lambda program: []
        wall.act(dict(do='obs'))
        self.assertEqual((asked, wall.state['view']), ([wall.OBS], 'obs'))
        self.assertEqual(wall.OBS.name, 'obs64.exe')
        self.assertFalse(wall.APPS['obs']['keys'])
        wall.act(dict(do='view', view='obs'))  # every app is a view the page may ask for

    def test_obs_log_says_what_it_is_doing(self):
        start, stop = '12:00:00.000: ==== %s Start ====================\n', '12:00:01.000: ==== %s Stop =====================\n'
        self.assertEqual(wall.obs_said('12:00:00.000: ==== Startup complete ====\n'), [])
        self.assertEqual(wall.obs_said(start % 'Streaming'), ['streaming'])
        self.assertEqual(wall.obs_said(start % 'Streaming' + stop % 'Streaming' + start % 'Recording'), ['recording'])
        self.assertEqual(wall.obs_said(start % 'Recording' + start % 'Streaming'), ['recording', 'streaming'])
        self.assertEqual(wall.obs_said(start % 'Streaming' + '12:00:02.000: ==== Shutting down ====\n'), [])

    def test_the_tiles_are_placed_inside_the_walls_window(self):
        where = (2560, 0, 1920, 1080)
        self.assertEqual(wall.tiles_box(where, {}), where)  # until the page has said where they are
        tiles = dict(left=0, top=70.4, width=1080.6, height=649.6, scale=1.5)
        self.assertEqual(wall.tiles_box(where, tiles), (2560, 106, 1621, 974))
        self.assertEqual(wall.tiles_box(where, dict(tiles, width=5000))[2], 1920)  # never wider than the window
        self.assertEqual(wall.under_strip(where, tiles), (2560, 106, 1920, 974))   # Exodus takes the movers' column too

    def test_switching_apps_parks_them_and_restores_only_on_shutdown(self):
        for view in wall.APPS:
            turns = iter([view, 'wall', view, 'wall', None])
            def wait(seconds):
                next_view = next(turns)
                wall.state['view'] = next_view
                return next_view is None
            with patch.object(wall.ending, 'wait', side_effect=wait), \
                    patch.dict(wall.area, dict(left=0, top=70, width=1000, height=650, scale=1)), \
                    patch.object(wall.appwindow, 'windows_of', return_value=[1]), \
                    patch.object(wall.appwindow, 'placement', return_value='original') as placement, \
                    patch.object(wall.appwindow, 'titled', return_value=2), \
                    patch.object(wall.appwindow, 'outline', return_value=(3840, 0, 1280, 720)), \
                    patch.object(wall.appwindow, 'taskbar_button'), \
                    patch.object(wall.appwindow, 'bring_forward'), \
                    patch.object(wall.win, 'cover_on', return_value=False), \
                    patch.object(wall.appwindow, 'lay_over', return_value=True) as lay, \
                    patch.object(wall.appwindow, 'step_aside') as park, \
                    patch.object(wall.appwindow, 'let_go') as release:
                wall.follow_app(view)
                placement.assert_called_once_with(1)
                self.assertEqual(lay.call_count, 2)
                self.assertEqual(park.call_count, 2)
                release.assert_called_once_with(1, 'original')

    def test_removing_the_site_brings_the_charts_back(self):
        wall.act(dict(do='site', name='Work', url='https://example.com/calls'))
        wall.act(dict(do='view', view='site'))
        wall.act(dict(do='site', name='', url=''))
        self.assertEqual(wall.state['view'], 'wall')
        self.assertEqual(wall.state['site']['url'], '')


def streamed(symbol, price, kind, hours=None):
    """One of Yahoo's pricing messages as it arrives: symbol, price, what it is, which session it traded in."""
    import base64
    import struct
    data = bytes([0x0a, len(symbol)])+symbol.encode()+b'\x15'+struct.pack('<f', price)+bytes([0x30, kind])
    if hours is not None:
        data += bytes([0x38, hours])
    return dict(message=base64.b64encode(data).decode())


class Idle(unittest.TestCase):
    """Exodus, OBS and the site are closed after an hour off the wall, with guards."""
    setUp = Actions.setUp  # the same throwaway copy of the state

    def test_leaving_a_view_is_noted_and_counts_toward_the_hour(self):
        wall.state['site'] = dict(name='Work', url='https://example.com')
        wall.act(dict(do='view', view='site'))
        self.assertFalse(wall.idle('site'))  # showing
        wall.act(dict(do='view', view='wall'))
        self.assertIn('site', wall.state['shown'])
        self.assertFalse(wall.idle('site'))
        wall.state['shown']['site'] -= wall.IDLE_CLOSE + 1
        self.assertTrue(wall.idle('site'))

    def test_the_music_sleeps_until_asked_for_and_never_while_a_song_plays(self):
        self.assertTrue(wall.idle('music'))  # not started with the wall
        wall.act(dict(do='view', view='music'))
        self.assertFalse(wall.idle('music'))  # showing
        wall.act(dict(do='view', view='wall'))
        self.assertFalse(wall.idle('music'))  # within the hour
        wall.state['shown']['music'] -= wall.IDLE_CLOSE + 1
        self.assertTrue(wall.idle('music'))
        wall.note_music(dict(playing=True, title='One More Time', artist='Daft Punk'))
        self.assertFalse(wall.idle('music'))  # a song is playing
        self.assertEqual(wall.music_now(), dict(open=True, playing=True, title='One More Time', artist='Daft Punk'))
        wall.note_music(dict(playing=False, title='One More Time', artist='Daft Punk'))
        self.assertFalse(wall.idle('music'))  # the hour starts when the song stops
        wall.state['shown']['music'] -= wall.IDLE_CLOSE + 1
        self.assertTrue(wall.idle('music'))

    def test_a_music_window_that_has_gone_quiet_is_not_playing(self):
        wall.note_music(dict(playing=True, title='Song', artist='Band'))
        wall.music['at'] -= wall.MUSIC_STALE + 1
        self.assertEqual(wall.music_now(), dict(open=False, playing=False, title='', artist=''))
        with self.assertRaises(ValueError):
            wall.order_music('toggle')  # nobody there to press the button

    def test_orders_reach_the_player_as_a_count_and_a_button(self):
        wall.note_music(dict(playing=False))
        before = wall.music['asked']
        wall.order_music('toggle')
        wall.order_music('next')
        self.assertEqual((wall.music['asked'], wall.music['do'], wall.MUSIC_ORDERS['next']), (before + 2, 'next', 'next'))
        with self.assertRaises(ValueError):
            wall.order_music('delete everything')

    def test_mute_reaches_the_player_only_while_a_song_plays(self):
        wall.note_music(dict(playing=False))
        with self.assertRaises(ValueError):
            wall.order_music('mute')  # paused: the mouse button leaves it alone
        wall.note_music(dict(playing=True))
        before = wall.music['asked']
        wall.order_music('mute')
        self.assertEqual((wall.music['asked'], wall.music['do'], wall.MUSIC_ORDERS['mute']), (before + 1, 'mute', 'mute'))

    def test_a_video_pauses_the_music_only_while_a_song_plays(self):
        wall.note_music(dict(playing=False))
        with self.assertRaises(ValueError):
            wall.order_music('pause')  # already stopped: pressing play/pause would start it
        wall.note_music(dict(playing=True))
        wall.order_music('pause')
        self.assertEqual(wall.music['do'], 'toggle')  # the player's play/pause button

    def test_put_away_guards(self):
        closed = []
        with patch.object(wall.appwindow, 'windows_of', return_value=[5, 6]),                 patch.object(wall.appwindow, 'close', side_effect=lambda window, was=None: closed.append((window, was))),                 patch.object(wall, 'obs_doing', return_value=['recording']),                 patch.object(wall.appwindow, 'out_of_sight', side_effect=lambda window: window == 5):
            self.assertFalse(wall.put_away('obs', None, None))      # live: left alone
            self.assertFalse(wall.put_away('exodus', 5, 'was'))     # window 6 is out in front of you
            self.assertTrue(wall.put_away('exodus', 6, 'was'))      # the one on screen is the wall's own
        self.assertEqual(closed, [(5, None), (6, 'was')])


class Streaming(unittest.TestCase):
    def setUp(self):
        self.live = dict(wall.live)
        wall.live.clear()

    def tearDown(self):
        wall.live.clear()
        wall.live.update(self.live)

    def test_a_stock_moves_only_on_regular_trades(self):
        wall.read_yahoo(streamed('AAPL', 200.0, 8, 1))
        for hours in (None, 2, 3, 4):   # before the open, after the close, extended, overnight
            wall.read_yahoo(streamed('AAPL', 250.0, 8, hours))
        wall.read_yahoo(streamed('SPY', 700.0, 20, 4))
        self.assertEqual(wall.live['AAPL'][0], 200.0)
        self.assertNotIn('SPY', wall.live)

    # Tuesday 2026-12-08 at 11:00 and at 20:00 New York time (EST, UTC-5).
    OPEN, CLOSED = 1796745600, 1796778000

    def finnhub(self, symbol, price, at):
        wall.read_finnhub(dict(type='trade', data=[dict(s=symbol, p=price, t=at*1000, v=1)]))

    def test_finnhub_fills_in_only_while_yahoo_is_quiet(self):
        wall.yahoo_at.clear()
        with patch.object(wall.time, 'time', return_value=self.OPEN+5):
            self.finnhub('NVDA', 180.0, self.OPEN)          # Yahoo never sent NVDA: Finnhub moves it
            wall.yahoo_at['AAPL'] = self.OPEN               # Yahoo did, five seconds ago: Finnhub waits
            self.finnhub('AAPL', 300.0, self.OPEN)
        with patch.object(wall.time, 'time', return_value=self.OPEN+wall.FINNHUB_GAP):
            self.finnhub('AAPL', 301.0, self.OPEN+19)       # and takes over once Yahoo has gone quiet
        self.assertEqual(wall.live['NVDA'][0], 180.0)
        self.assertEqual(wall.live['AAPL'], (301.0, self.OPEN+19))

    def test_finnhub_moves_stocks_only_in_the_regular_session(self):
        wall.yahoo_at.clear()
        self.finnhub('MSFT', 400.0, self.CLOSED)
        self.finnhub('MSFT', 400.0, self.OPEN+4*86400)      # Saturday
        self.assertNotIn('MSFT', wall.live)

    def test_finnhub_names_and_noise(self):
        wall.yahoo_at.clear()
        self.finnhub('BRK.B', 500.0, self.OPEN)
        wall.read_finnhub(dict(type='ping'))
        self.assertEqual(wall.live['BRK-B'][0], 500.0)
        self.assertEqual(wall.finnhub_subscribe(['BRK-B']), [dict(type='subscribe', symbol='BRK.B')])
        self.assertTrue(all(map(wall.is_stock, ['SPY', 'BRK-B', 'GOOGL'])))
        self.assertFalse(any(map(wall.is_stock, ['ES=F', '^VIX', 'DX-Y.NYB', 'BTC-USD', 'EURUSD=X'])))

    def test_futures_and_coins_always_move(self):
        wall.read_yahoo(streamed('ES=F', 6000.0, 18))
        wall.read_yahoo(streamed('DOGE-EUR', 0.5, 41, 1))
        self.assertEqual(wall.live['ES=F'][0], 6000.0)
        self.assertEqual(wall.live['DOGE-EUR'][0], 0.5)


class CallButton(unittest.TestCase):
    """The mouse button's ask to press the calling tool's call button, and the site window's answer."""
    def setUp(self):
        self.state, self.calls = copy.deepcopy(wall.state), dict(wall.calls)
        wall.state['view'] = 'site'
        cover = patch.object(wall.win, 'cover_on', return_value=False)
        cover.start()
        self.addCleanup(cover.stop)

    def tearDown(self):
        wall.state.clear()
        wall.state.update(self.state)
        wall.calls.update(self.calls)

    def ask(self, pressed):
        """Ask, with a site window that answers as soon as it sees the count go up."""
        before = wall.calls['asked']
        def site_window():
            while wall.calls['asked'] == before:
                time.sleep(0.01)
            wall.call_answered(wall.calls['asked'], pressed)
        answer = threading.Thread(target=site_window)
        answer.start()
        try:
            return wall.ask_call(wait=5)
        finally:
            answer.join()

    def test_pressed_when_the_page_has_the_button(self):
        self.assertTrue(self.ask(True)[0])

    def test_not_pressed_when_the_page_has_no_button(self):
        self.assertFalse(self.ask(False)[0])

    def test_no_answer_is_no_call(self):
        self.assertFalse(wall.ask_call(wait=0.05)[0])

    def test_never_asked_while_the_site_is_out_of_sight(self):
        before = wall.calls['asked']
        wall.state['view'] = 'wall'
        self.assertFalse(wall.ask_call(wait=5)[0])
        wall.state['view'] = 'site'
        with patch.object(wall.win, 'cover_on', return_value=True):
            self.assertFalse(wall.ask_call(wait=5)[0])
        self.assertEqual(wall.calls['asked'], before)

    def test_an_old_answer_does_not_count_for_a_new_ask(self):
        wall.call_answered(wall.calls['asked'], True)
        self.assertFalse(wall.ask_call(wait=0.05)[0])


# A stand-in page for PRESS_CALL: just enough of the DOM (buttons with ids, words, disabled) to run the script
# the site window runs, in node. Prints what the script returned and which buttons were clicked.
FAKE_PAGE = r"""
const page = JSON.parse(process.argv[2]), clicked = [];
const button = b => ({ id: b.id || '', disabled: !!b.disabled, innerText: b.text, textContent: b.text, tagName: 'BUTTON',
  getAttribute: name => name === 'aria-label' ? (b.label || null) : null, getClientRects: () => [1],
  matches: sel => sel.includes('button'), click: () => clicked.push(b.id || b.text), shadowRoot: null });
const all = page.map(button);
globalThis.document = { querySelectorAll: sel => sel === '*' ? all : [], readyState: 'complete' };
globalThis.location = { href: 'https://crm.example.com/#leads' };
const result = eval(process.argv[1]);
console.log(JSON.stringify({ result, clicked }));
"""


@unittest.skipUnless(shutil.which('node'), 'node is not on PATH')
class CallButtonScript(unittest.TestCase):
    """The script the site window runs on a press, against stand-in pages: the CRM's Call by its id, words else."""
    def press(self, page, click=True):
        script = wall.PRESS_CALL % ('true' if click else 'false')
        out = subprocess.run(['node', '-e', FAKE_PAGE, script, json.dumps(page)], capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def test_the_crm_call_button_is_pressed_by_its_id(self):
        seen = self.press([dict(text='Call back'), dict(id='call-btn', text='Call'), dict(text='Skip')])
        self.assertEqual(seen['clicked'], ['call-btn'])
        self.assertEqual(seen['result']['action'], 'call')

    def test_a_crm_on_a_call_has_nothing_to_press(self):
        # Its Call is disabled ("On the phone") and it has no hang-up: the press mutes the video instead.
        seen = self.press([dict(id='call-btn', text='On the phone', disabled=True), dict(text='Call back')])
        self.assertEqual(seen['clicked'], [])
        self.assertFalse(seen['result']['pressed'])
        self.assertEqual(seen['result']['found'], 1)

    def test_a_dry_run_presses_nothing(self):
        seen = self.press([dict(id='call-btn', text='Call')], click=False)
        self.assertEqual(seen['clicked'], [])
        self.assertTrue(seen['result']['usable'])

    def test_other_tools_still_go_by_their_words(self):
        self.assertEqual(self.press([dict(text='Hang up'), dict(text='Call now')])['clicked'], ['Hang up'])
        self.assertEqual(self.press([dict(text='CALL NOW')])['clicked'], ['CALL NOW'])
        self.assertEqual(self.press([dict(text='Call')])['clicked'], [])  # words alone must match whole


def chart(price):
    """A minimal Yahoo chart answer with one bar."""
    return {'chart': {'result': [{'meta': {'regularMarketPrice': price, 'previousClose': 100.0},
                                  'timestamp': [300], 'indicators': {'quote': [{'open': [100.0], 'high': [101.0],
                                  'low': [99.0], 'close': [100.5], 'volume': [10]}]}}]}}


class StaleWhileRefreshing(unittest.TestCase):
    """A stale series is answered at once and refreshed in the background, so a slow Yahoo never holds a request."""

    def setUp(self):
        self.cache = patch.object(wall, 'cache', {})
        self.cache.start()
        self.addCleanup(self.cache.stop)

    def settle(self):
        for _ in range(200):
            with wall.refreshing_lock:
                if not wall.refreshing:
                    return
            time.sleep(0.01)
        self.fail('background refresh did not finish')

    def test_a_stale_series_answers_at_once_and_refreshes_behind(self):
        with patch.object(wall, 'fetch', return_value=chart(110.0)):
            self.assertEqual(wall.series('SPY', '1M')['price'], 110.0)
        key = ('SPY', '1M')
        wall.cache[key] = (0, wall.cache[key][1])  # make it stale
        release = threading.Event()
        def slow(url):
            release.wait(2)
            return chart(120.0)
        with patch.object(wall, 'fetch', side_effect=slow):
            began = time.monotonic()
            self.assertEqual(wall.series('SPY', '1M')['price'], 110.0)
            self.assertEqual(wall.series('SPY', '1M')['price'], 110.0)  # one refresh, not two
            self.assertLess(time.monotonic()-began, 0.5)
            release.set()
            self.settle()
        self.assertEqual(wall.series('SPY', '1M')['price'], 120.0)

    def test_a_failed_refresh_keeps_the_numbers_marked_stale_and_tries_again(self):
        with patch.object(wall, 'fetch', return_value=chart(110.0)):
            wall.series('SPY', '1M')
        key = ('SPY', '1M')
        wall.cache[key] = (0, wall.cache[key][1])
        with patch.object(wall, 'fetch', side_effect=OSError('down')):
            wall.series('SPY', '1M')
            self.settle()
        self.assertTrue(wall.cache[key][1].get('stale'))
        self.assertEqual(wall.cache[key][0], 0)
        with patch.object(wall, 'fetch', return_value=chart(130.0)):
            wall.series('SPY', '1M')
            self.settle()
        self.assertEqual(wall.series('SPY', '1M')['price'], 130.0)
        self.assertNotIn('stale', wall.cache[key][1])

    def test_the_first_fetch_still_waits(self):
        with patch.object(wall, 'fetch', return_value=chart(110.0)):
            self.assertEqual(wall.series('QQQ', '1M')['price'], 110.0)


if __name__ == '__main__':
    unittest.main()
