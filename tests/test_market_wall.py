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

FRESH = copy.deepcopy(wall.state)  # as the program starts, before any file is read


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

    def test_replace_keeps_the_place(self):
        wall.state['symbols'] = [dict(symbol=f'S{n}', name='') for n in range(wall.MAX_SYMBOLS)]  # a full wall too
        wall.act(dict(do='replace', old='S1', symbol='amd', name='AMD'))
        self.assertEqual([entry['symbol'] for entry in wall.state['symbols']][:3], ['S0', 'AMD', 'S2'])
        self.assertEqual(len(wall.state['symbols']), wall.MAX_SYMBOLS)
        self.assertEqual(wall.state['board'], wall.state['version'])  # the page draws its tiles anew
        for wrong in (dict(old='S1', symbol='NVDA'), dict(old='S0', symbol='S2'), dict(old='S0', symbol='no good!'), dict(symbol='NVDA')):
            with self.assertRaises(ValueError):
                wall.act(dict(wrong, do='replace'))
        self.assertEqual(wall.state['version'], 2)

    def order(self):
        return [entry['symbol'] for entry in wall.state['symbols']]

    def test_two_cards_swap_places_and_the_others_stay(self):
        wall.state['symbols'] = [dict(symbol=symbol, name=symbol.lower()) for symbol in 'ABCDE']
        wall.act({'do': 'swap', 'symbol': 'B', 'with': 'E'})
        self.assertEqual(self.order(), list('AECDB'))
        self.assertEqual(wall.state['symbols'][1], dict(symbol='E', name='e'))  # the name goes along
        self.assertEqual(wall.state['board'], wall.state['version'])            # the page draws its tiles anew
        wall.act({'do': 'swap', 'symbol': 'B', 'with': 'E'})
        self.assertEqual(self.order(), list('ABCDE'))

    def test_a_swap_with_a_card_that_is_gone_changes_nothing(self):
        wall.state['symbols'] = [dict(symbol=symbol, name='') for symbol in 'ABC']
        for wrong in ({'symbol': 'A', 'with': 'X'}, {'symbol': 'X', 'with': 'A'}, {'symbol': 'A', 'with': 'A'}, {'symbol': 'A'}, {}):
            with self.assertRaises(ValueError):
                wall.act(dict(wrong, do='swap'))
        self.assertEqual((self.order(), wall.state['version']), (list('ABC'), 1))
        self.assertFalse(wall.STATE.exists())

    def restart(self):
        """What a new start of the wall makes of the files."""
        wall.state.clear()
        wall.state.update(copy.deepcopy(FRESH))
        wall.load()
        return self.order()

    def swapped(self):
        wall.state.update(dense=True, strip=True, symbols=[dict(symbol=symbol, name='') for symbol in 'ABCD'], range='5D',
                          site=dict(name='Work', url='https://example.com/'))
        wall.act({'do': 'swap', 'symbol': 'A', 'with': 'D'})

    def test_the_new_order_is_there_after_a_restart(self):
        self.swapped()
        self.assertEqual(self.restart(), list('DBCA'))
        self.assertEqual((wall.state['range'], wall.state['site']['name']), ('5D', 'Work'))

    def test_a_first_start_shows_the_default_cards(self):
        self.assertEqual(self.restart(), [symbol for symbol, _ in wall.DEFAULT])

    def test_a_damaged_file_neither_stops_the_wall_nor_loses_cards(self):
        for damage in ('', '{"version": 3, "symb', '[]', 'null', '{"symbols": "A"}', '{"symbols": [{"symbol": "A"}, 7, {"symbol": null}]}'):
            with self.subTest(damage):
                self.swapped()
                order = self.order()
                wall.STATE.write_text(damage, encoding='utf-8')
                self.assertEqual(self.restart(), order)
                self.assertEqual(wall.STATE.with_name('state.damaged.json').read_text(encoding='utf-8'), damage)

    def test_with_the_spare_copy_gone_too_what_can_be_read_is_kept(self):
        wall.STATE.write_text(json.dumps(dict(dense=True, strip=True, symbols=[dict(symbol='A', name=5), 7, dict(symbol='B', range='1Y'), dict(symbol='A')])), encoding='utf-8')
        self.assertEqual(self.restart(), ['A', 'B'])
        self.assertEqual(wall.state['symbols'], [dict(symbol='A', name=''), dict(symbol='B', name='')])
        wall.STATE.write_text('nonsense', encoding='utf-8')
        wall.spare().unlink(missing_ok=True)
        self.assertEqual(self.restart(), [symbol for symbol, _ in wall.DEFAULT])

    def test_a_setting_of_the_wrong_kind_costs_only_itself(self):
        wall.STATE.write_text(json.dumps(dict(dense=True, strip=True, symbols=[dict(symbol='B', name=''), dict(symbol='A', name='')], version='x', board=None,
                                              range='7W', view=['wall'], site='https://example.com/', shown=dict(wall='x'), full=True)), encoding='utf-8')
        self.assertEqual(self.restart(), ['B', 'A'])
        self.assertEqual((wall.state['version'], wall.state['range'], wall.state['full']), (1, '1D', True))
        for key in ('view', 'site', 'shown', 'board'):
            self.assertNotIn(key, wall.state)
        wall.act({'do': 'swap', 'symbol': 'A', 'with': 'B'})
        self.assertEqual(self.restart(), ['A', 'B'])

    def test_a_wall_from_before_the_strip_is_still_brought_up_to_date(self):
        wall.STATE.write_text(json.dumps(dict(range='1D', symbols=[dict(symbol='^VIX', name=''), dict(symbol='AMD', name='')])), encoding='utf-8')
        self.assertEqual(self.restart(), ['AMD', *(symbol for symbol, _ in wall.DEFAULT)])
        self.assertEqual(self.restart(), ['AMD', *(symbol for symbol, _ in wall.DEFAULT)])  # once

    def test_an_order_that_cannot_be_saved_is_not_shown(self):
        self.swapped()
        with patch.object(wall.store, 'save_json', side_effect=PermissionError('open elsewhere')), self.assertRaises(ValueError):
            wall.act({'do': 'swap', 'symbol': 'B', 'with': 'C'})
        self.assertEqual(self.order(), list('DBCA'))
        self.assertEqual(self.restart(), list('DBCA'))

    def test_a_file_somebody_is_reading_is_saved_a_moment_later(self):
        self.swapped()
        reader = open(wall.STATE, encoding='utf-8')
        threading.Timer(0.06, reader.close).start()
        wall.act({'do': 'swap', 'symbol': 'B', 'with': 'C'})
        self.assertEqual(self.restart(), list('DCBA'))

    def test_a_wall_with_no_cards_stays_empty(self):
        wall.STATE.write_text(json.dumps(dict(dense=True, strip=True, symbols=[])), encoding='utf-8')
        self.assertEqual(self.restart(), [])

    def test_the_spare_copy_keeps_up_with_everything_chosen(self):
        wall.STATE.write_text(json.dumps(dict(range='1D', symbols=[dict(symbol='AMD', name='')])), encoding='utf-8')
        cards = self.restart()                                    # an old file, brought up to date
        wall.act(dict(do='site', name='CRM', url='https://crm.example.com/'))
        wall.STATE.write_text('nonsense', encoding='utf-8')
        self.assertEqual((self.restart(), wall.state['site']['name']), (cards, 'CRM'))
        wall.STATE.unlink()
        self.assertEqual(self.restart(), cards)

    def test_the_spare_copy_is_not_written_at_a_change_of_view(self):
        self.swapped()
        before = wall.spare().read_bytes()
        wall.act(dict(do='view', view='nova'))
        self.assertEqual(wall.spare().read_bytes(), before)
        wall.act(dict(do='remove', symbol='A'))
        self.assertEqual([entry['symbol'] for entry in json.loads(wall.spare().read_bytes())['symbols']], list('DBC'))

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

    def test_a_view_takes_the_whole_wall_or_only_the_tiles_place(self):
        import queue
        page, where = queue.Queue(), (-2160, 0, 2160, 1068)
        tiles = dict(left=0, top=70.4, width=1219, height=641, scale=1.5, page=[1440, 712])
        with patch.object(wall, 'listeners', {page}), patch.dict(wall.area, tiles, clear=True), patch.dict(wall.state, dict(view='status', full=False)):
            self.assertEqual(wall.tiles_box(where, wall.view_area()), wall.tiles_box(where, tiles))
            wall.act(dict(do='full'))
            self.assertEqual(wall.tiles_box(where, wall.view_area()), where)
            self.assertEqual(page.get_nowait(), dict(look='status', version=wall.state['version'], full=True))
            wall.act(dict(do='full', on=True))  # said outright, it is not switched back
            self.assertTrue(wall.state['full'])
            wall.act(dict(do='full'))
            self.assertFalse(wall.state['full'])

    def test_switching_apps_parks_them_and_restores_only_on_shutdown(self):
        for view in wall.APPS:
            turns = iter([view, 'wall', view, 'wall', None])
            def rest(version):
                next_view = next(turns)
                wall.state['view'] = next_view
                return next_view is None
            with patch.object(wall, 'rest', side_effect=rest), \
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

    def test_the_status_view_and_novas_mic_reach_the_page_at_once(self):
        import queue
        page = queue.Queue()
        with patch.object(wall, 'listeners', {page}):
            wall.act(dict(do='view', view='status'))
            self.assertEqual(wall.state['view'], 'status')
            self.assertEqual(page.get_nowait(), dict(look='status', version=wall.state['version'], full=False))
            wall.act(dict(do='view', view='status'))
            self.assertTrue(page.empty())
            version = wall.state['version']
            wall.act(dict(do='mic', on=True))
            self.assertEqual(page.get_nowait(), dict(mic=True))
            self.assertEqual(wall.state['version'], version)
        with patch.object(wall, 'listeners', set()), self.assertRaises(ValueError):
            wall.act(dict(do='mic', on=True))

    def test_a_change_of_view_does_not_have_the_tiles_drawn_again(self):
        wall.act(dict(do='range', range='1M'))
        board = wall.state['board']
        self.assertEqual(board, wall.state['version'])
        wall.act(dict(do='view', view='status'))
        self.assertEqual(wall.state['board'], board)

    def test_a_waiting_window_hears_a_change_at_once(self):
        import threading
        import time
        version, took = wall.state['version'], []
        def wait():
            began = time.monotonic()
            wall.rest(version, 5)
            took.append(time.monotonic()-began)
        waiting = threading.Thread(target=wait)
        waiting.start()
        time.sleep(0.05)
        wall.act(dict(do='view', view='status'))
        waiting.join(6)
        self.assertLess(took[0], 2)
        began = time.monotonic()
        wall.rest(version, 5)  # a change that came before the wait is not missed
        self.assertLess(time.monotonic()-began, 2)

    def test_a_view_only_passed_does_not_put_off_its_closing(self):
        wall.act(dict(do='view', view='status'))
        wall.state['shown'] = dict(status=5.0)
        wall.act(dict(do='view', view='wall'))
        self.assertEqual(wall.state['shown']['status'], 5.0)
        wall.act(dict(do='view', view='status'))
        wall.entered['at'] -= wall.PASSING
        wall.act(dict(do='view', view='wall'))
        self.assertGreater(wall.state['shown']['status'], 5.0)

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

    def test_the_deck_gets_the_cover_and_how_far_the_song_is(self):
        song = dict(playing=True, title='Song', artist='Band', cover='data:image/jpeg;base64,AAAA', time=10, length=200)
        wall.note_music(song)
        wall.music['at'] -= 3  # the player spoke three seconds ago
        change = wall.music['change']
        told = wall.song_after(-1)
        self.assertEqual((told['cover'], told['length'], round(told['time'])), (song['cover'], 200, 13))
        wall.note_music(dict(song, time=14))
        self.assertEqual(wall.music['change'], change)  # time passing is no news
        wall.note_music(dict(song, cover='https://example.com/a.jpg', time='x'))
        self.assertEqual((wall.music['cover'], wall.music['time']), ('', 0))

    def test_the_next_song_is_told_the_moment_the_player_names_it(self):
        song = dict(playing=True, title='One More Time', artist='Daft Punk')
        wall.note_music(song)
        change = wall.music['change']
        wall.note_music(song)
        self.assertEqual(wall.music['change'], change)  # the same word again is no news
        self.assertEqual(wall.song_after(change, 0.01)['title'], 'One More Time')  # nothing new: as it is, after the wait
        threading.Timer(0.05, wall.note_music, [dict(song, title='Aerodynamic')]).start()
        began = time.monotonic()
        self.assertLessEqual(dict(open=True, playing=True, title='Aerodynamic', artist='Daft Punk', change=change+1).items(), wall.song_after(change, 5).items())
        self.assertLess(time.monotonic()-began, 1)

    def test_novas_microphone_switched_anywhere_is_told_at_once(self):
        change = wall.mic_after(-1, 0)['change']
        self.assertEqual(wall.mic_after(change, 0.01)['change'], change)  # nothing was said
        for on in (True, False):
            threading.Timer(0.05, wall.act, [dict(do='mic-is', on=on)]).start()
            began = time.monotonic()
            told = wall.mic_after(change, 5)
            self.assertEqual(told, dict(on=on, change=change+1))
            self.assertLess(time.monotonic()-began, 1)
            change = told['change']

    def test_an_order_to_the_player_is_not_waited_past(self):
        wall.note_music(dict(playing=True))
        heard = wall.music['asked']
        wall.order_music('next')  # while the music window was busy, so it missed the nudge
        began = time.monotonic()
        wall.rest(wall.state['version'], 5, ask=heard)
        self.assertLess(time.monotonic()-began, 1)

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


class PageWatching(unittest.TestCase):
    def run_watch(self, seconds, heard):
        watch = wall.PageWatch(0)
        return [(now, todo) for now in range(1, seconds) if (todo := watch.check(now, heard(now)))]

    def test_left_alone_while_it_reports(self):
        self.assertEqual(self.run_watch(2000, lambda now: now), [])
        self.assertEqual(self.run_watch(2000, lambda now: now//60*60), [])  # timers slowed to one a minute

    def test_reload_then_restart(self):
        silent = wall.PAGE_SILENT
        self.assertEqual(self.run_watch(2*silent+10, lambda now: 0), [(silent, 'reload'), (2*silent, 'restart')])

    def test_a_page_that_came_back_is_reloaded_again_next_time(self):
        done = self.run_watch(640, lambda now: 200 if now >= 200 else 0)
        self.assertEqual(done, [(150, 'reload'), (350, 'reload'), (500, 'restart')])

    def test_sleep_is_not_silence(self):
        watch = wall.PageWatch(0)
        watch.check(1, 1)
        self.assertIsNone(watch.check(9000, 1))

    def test_what_a_failure_needs(self):
        self.assertEqual(wall.wallwindow.cure('RenderProcessExited'), 'reload')
        self.assertEqual(wall.wallwindow.cure('BrowserProcessExited'), 'close')
        self.assertIsNone(wall.wallwindow.cure('GpuProcessExited'))
        tries, waits = 0, []
        for _ in range(6):
            tries, wait = wall.wallwindow.retry(tries, 5)
            waits.append(wait)
        self.assertEqual(waits, [1, 2, 5, 15, 30, 30])
        self.assertEqual(wall.wallwindow.retry(tries, 61), (1, 1))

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


def day_chart(bars, ends, price, previous=100.0):
    """A Yahoo chart answer for a stock: these bars, in sessions that end at these times."""
    opens, highs, lows, closes, times, volumes = (list(column) for column in zip(*bars))
    return {'chart': {'result': [{
        'meta': {'regularMarketPrice': price, 'previousClose': previous, 'instrumentType': 'EQUITY',
                 'currentTradingPeriod': {'regular': {'start': ends[-1]-23400, 'end': ends[-1]}},
                 'tradingPeriods': [[{'start': end-23400, 'end': end}] for end in ends]},
        'timestamp': times,
        'indicators': {'quote': [{'open': opens, 'high': highs, 'low': lows, 'close': closes, 'volume': volumes}]}}]}}


class QuoteBar(unittest.TestCase):
    """Yahoo ends an intraday series with the last quote as a bar of its own. It is not one."""
    OPEN = 1797258600  # Monday 2026-12-14, 9:30 in New York
    CLOSE = OPEN+23400

    def day(self):
        return [(100.0, 101.0, 99.0, 100.5, self.OPEN+n*300, 10) for n in range(78)]

    def test_the_closing_print_joins_the_last_bar(self):
        bars = self.day()+[(98.5, 98.5, 98.5, 98.5, self.CLOSE, 0)]
        folded = wall.fold_quote(bars, {self.CLOSE}, 300)
        self.assertEqual(len(folded), 78)
        self.assertEqual(folded[0][4], self.OPEN)                      # the opening bar is still there
        self.assertEqual(folded[-1], (100.0, 101.0, 98.5, 98.5, self.CLOSE-300, 10))  # closed at the print, which was its low

    def test_the_quote_of_a_bar_still_forming_joins_it(self):
        bars = self.day()[:13]+[(102.0, 102.0, 102.0, 102.0, self.OPEN+12*300+137, 0)]
        folded = wall.fold_quote(bars, {self.CLOSE}, 300)
        self.assertEqual(len(folded), 13)
        self.assertEqual(folded[-1][1:5], (102.0, 99.0, 102.0, self.OPEN+12*300))  # a new high, the same bar

    def test_a_real_bar_is_left_alone(self):
        day = self.day()
        self.assertEqual(wall.fold_quote(day, {self.CLOSE}, 300), day)                      # has volume, is not flat
        quiet = day[:5]+[(100.0, 100.0, 100.0, 100.0, self.OPEN+5*300, 0)]
        self.assertEqual(wall.fold_quote(quiet, {self.CLOSE}, 300), quiet)                  # flat, but a whole bar later
        self.assertEqual(wall.fold_quote(quiet, {self.CLOSE}, None), quiet)                 # daily bars: never by spacing
        self.assertEqual(wall.fold_quote(day[:1], {self.CLOSE}, 300), day[:1])
        self.assertEqual(wall.fold_quote([], set(), 300), [])

    def test_a_finished_day_is_drawn_from_its_opening_bar(self):
        bars = self.day()+[(98.5, 98.5, 98.5, 98.5, self.CLOSE, 0)]
        with patch.object(wall, 'cache', {}), patch.object(wall, 'fetch', return_value=day_chart(bars, [self.CLOSE], 98.5)):
            tile = wall.series('SPY', '1D')
        self.assertEqual(len(tile['candles']), 39)                # ten-minute candles, 9:30 to 16:00
        self.assertEqual(tile['candles'][0][4], self.OPEN)        # it began at 9:35 with the print counted as a bar
        self.assertEqual(tile['candles'][-1][4], self.CLOSE-600)
        self.assertEqual(tile['candles'][-1][3], 98.5)            # and still ends on the closing price

    def test_session_ends_are_read_from_either_shape(self):
        meta = {'currentTradingPeriod': {'regular': {'end': 30}}, 'tradingPeriods': [[{'end': 10}], {'end': 20}, None]}
        self.assertEqual(wall.session_ends(meta), {10, 20, 30})
        self.assertEqual(wall.session_ends({}), set())


class FeedRetry(unittest.TestCase):
    def test_a_feed_that_keeps_being_refused_is_asked_less_and_less(self):
        waits = [wall.feed_wait(refused) for refused in range(8)]
        self.assertEqual(waits[0], 2)                      # a working connection that dropped: at once, as before
        self.assertEqual(waits, sorted(waits))
        self.assertEqual(max(waits), 60)
        self.assertEqual(wall.feed_wait(10_000), 60)

    def test_a_change_of_symbols_reconnects_at_once(self):
        class Socket:
            closed = False
            def close(self):
                self.closed = True
        socket = Socket()
        with patch.object(wall, 'sockets', {'yahoo': socket}), patch.object(wall, 'reconnecting', set()) as marked:
            wall.resubscribe()
            self.assertTrue(socket.closed)
            self.assertEqual(marked, {'yahoo'})   # so the short connection is not counted as a refusal


class LiveFutures(unittest.TestCase):
    """The future now is OANDA's price now plus the measured gap (deskkit/livequotes.py)."""
    def setUp(self):
        self.saved = []
        self.live = wall.livequotes.Live(save=self.saved.append)
        self.now = time.time()

    def lead(self, price, ago):
        return self.live.lead('OANDA:SPX500_USD', price, self.now-ago, self.now)

    def test_the_gap_is_learned_from_late_prices_and_added(self):
        for n in range(5):
            self.assertIsNone(self.lead(7000+n, 900-n*30))        # nothing is claimed before the gap is known
        for n in range(3):
            self.live.learn('ES=F', 7056.5+n, self.now-900+n*30+1)
        self.assertEqual(self.lead(7010.1, 0), ('ES=F', 7066.5))  # to the future's own quarter-point step
        self.assertFalse(self.live.late('ES=F'))
        self.assertEqual(self.saved[-1]['ES=F']['gap'], 56.5)     # and a restart need not learn it again

    def test_a_silent_stream_is_not_called_live(self):
        self.live.held['ES=F'] = 50.0
        self.lead(7000, 0)
        self.live.learn('ES=F', 7049, self.now-600)
        self.assertEqual(self.live.quote('ES=F', self.now)['price'], 7050)
        self.assertIsNone(self.live.quote('ES=F', self.now+100))
        self.assertTrue(self.live.late('ES=F', self.now+100))
        self.assertFalse(self.live.late('ES=F', self.now+3600))   # shut, not late

    def test_the_estimate_is_checked_by_the_real_price(self):
        self.live.held['ES=F'] = 50.0
        self.lead(7000, 600)
        self.live.learn('ES=F', 7049, self.now-599)
        self.live.learn('ES=F', 7049, self.now-599)               # the same trade again counts once
        self.assertEqual(list(self.live.errors['ES=F']), [1.0])

    def test_cnbc_counts_only_when_it_is_real_time(self):
        row = dict(symbol='.VIX', last='15.68', last_time='2026-12-23T16:15:01.000-0500', previous_day_closing='17.35')
        ten = dict(symbol='US10Y', last='5.013%', last_time='2026-12-23T23:00:47.000-0500', previous_day_closing='5.028%', realTime='true')
        stock = dict(symbol='SPY', last='734.44', last_time='2026-12-23', ExtendedMktQuote=dict(last='735.61', last_time='2026-12-23T23:01:02.921-0500'))
        moved, beyond = self.live.poll(lambda url: dict(FormattedQuoteResult=dict(FormattedQuote=[dict(row, realTime='false'), ten, stock])), ['SPY'])
        self.assertEqual(moved, [('^TNX', 5.013)])
        self.assertEqual(self.live.quote('^TNX')['start'], 5.028)
        self.assertEqual(beyond[0][:2], ('SPY', 735.61))


class SidePanels(unittest.TestCase):
    def test_a_panel_yahoo_stopped_refreshing_is_named_stale(self):
        now = 1_000_000.0
        got = dict(breadth=now-30, sectors=now-wall.SIDE_STALE-1, gainers=now-3600, losers=now-wall.SIDE_STALE+5)
        with patch.dict(wall.side, got=got):
            self.assertEqual(wall.side_stale(now), ['gainers', 'sectors'])
        with patch.dict(wall.side, got={}):
            self.assertEqual(wall.side_stale(now), [])     # nothing fetched yet is "waiting", not stale

    def test_a_failed_refresh_keeps_the_numbers_and_their_age(self):
        kept = dict(at=0, breadth=dict(up=1, down=2, of=3), sectors=[dict(name='Tech', change=1.0)],
                    movers=dict(gainers=[dict(symbol='A', name='', price=1, change=2)]), base={}, got=dict(breadth=5.0, sectors=5.0, gainers=5.0))
        with patch.dict(wall.side, kept, clear=True), patch.object(wall, 'fetch', side_effect=OSError('down')), \
                patch.object(wall, 'series', return_value=dict(symbol='X', error='down')):
            told = wall.extras()
            self.assertEqual(told['breadth'], dict(up=1, down=2, of=3))
            self.assertEqual(told['sectors'], [dict(name='Tech', change=1.0)])
            self.assertEqual(told['movers']['gainers'][0]['symbol'], 'A')
            self.assertEqual(told['stale'], ['breadth', 'gainers', 'sectors'])
            self.assertEqual(told['strip'], [])


if __name__ == '__main__':
    unittest.main()
