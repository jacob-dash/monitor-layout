"""The Market Wall's own logic: run with  python -m unittest discover tests  from the Pepsi folder. Nothing
here reaches the network or the running wall, and the saved state file is never touched."""
import copy
import sys
import tempfile
import unittest
from pathlib import Path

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
        kept = (wall.STATE, copy.deepcopy(wall.state), wall.resubscribe)
        self.addCleanup(lambda: (setattr(wall, 'STATE', kept[0]), wall.state.clear(), wall.state.update(kept[1]),
                                 setattr(wall, 'resubscribe', kept[2])))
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

    def test_removing_the_site_brings_the_charts_back(self):
        wall.act(dict(do='site', name='Work', url='https://example.com/calls'))
        wall.act(dict(do='view', view='site'))
        wall.act(dict(do='site', name='', url=''))
        self.assertEqual(wall.state['view'], 'wall')
        self.assertEqual(wall.state['site']['url'], '')


if __name__ == '__main__':
    unittest.main()
