import time
import unittest

import market_ticker as t


def at(clock):
    return t.clock_today(clock)


class TodayItems(unittest.TestCase):
    def test_orders_and_drops_finished_events(self):
        now = at('2:00 PM')
        today = {
            'holidays': [{'name': 'Black Friday', 'icon': 'B'}],
            'events': [{'time': '9:00 AM to 10:00 AM', 'title': 'Gone'},
                       {'time': '1:30 PM to 3:00 PM', 'title': 'Meeting'},
                       {'time': '6:00 PM to 7:00 PM', 'title': 'Dinner'}],
            'reminders': [{'time': '4:00 PM', 'text': 'Call', 'at': at('4:00 PM'), 'late': False}],
            'anime': [{'title': 'Show', 'episode': 3, 'time': '11:00 PM'}],
        }
        items = t.today_items(today, now)
        self.assertEqual([i[3] for i in items], ['Black Friday', 'Meeting', 'Call', 'Dinner', 'Show ep 3'])
        self.assertEqual(items[1][2], 'Now')
        self.assertEqual(items[1][4], t.ACCENT)

    def test_light_day_borrows_upcoming(self):
        today = {'upcoming': [{'day': 'Sat', 'time': '3:00 PM', 'title': 'Game', 'at': time.time() + 9e4}]}
        items = t.today_items(today)
        self.assertEqual(items[0][2:4], ('Sat 3:00 PM', 'Game'))

    def test_bmp_drops_astral_characters(self):
        self.assertEqual(t.bmp('Party \U0001f389️'), 'Party')


class StatTiles(unittest.TestCase):
    MODULES = [('CPU', '5%', '100%', 5), ('GPU', '7%', '100%', 7), ('VRAM', '3/8 GB', '', 40),
               ('RAM', '20/64 GB', '', 30), ('C: FREE', '829 GB', '', 50), ('DOWN', '1 KB/s', '', None),
               ('UP', '2 KB/s', '', None), ('UPTIME', '3h 0m', '', None)]

    def labels(self, tiles):
        return [[module[0] for module in tile] for tile in tiles]

    def test_pairs_share_a_tile_and_disks_are_left_out(self):
        self.assertEqual(self.labels(t.stat_tiles(self.MODULES)),
                         [['CPU'], ['GPU'], ['RAM', 'VRAM'], ['DOWN', 'UP'], ['UPTIME']])

    def test_disks_on_request_and_ram_alone_without_a_gpu(self):
        modules = [m for m in self.MODULES if m[0] not in ('GPU', 'VRAM')]
        self.assertEqual(self.labels(t.stat_tiles(modules, disks=True)),
                         [['CPU'], ['RAM'], ['C: FREE'], ['DOWN', 'UP'], ['UPTIME']])


class GpuLine(unittest.TestCase):
    def test_unreported_temperature_keeps_the_rest(self):
        from deskkit import hwstats
        self.assertEqual(hwstats.parse_gpu('25, [Invalid Argument], 4084, 8188'), [25.0, None, 4084.0, 8188.0])

    def test_no_load_is_no_gpu(self):
        from deskkit import hwstats
        with self.assertRaises(ValueError):
            hwstats.parse_gpu('[N/A], 40, 1, 2')


if __name__ == '__main__':
    unittest.main()


class Remaining(unittest.TestCase):
    def test_shows_what_is_left(self):
        self.assertEqual([t.remaining(u) for u in (15, 22.4, 0, 100, 130)], [85, 78, 100, 0, 0])

    def test_celsius(self):
        self.assertEqual([t.celsius(f) for f in (32, 55, 70, 14, -40)], [0, 13, 21, -10, -40])


class Mic(unittest.TestCase):
    def test_looks(self):
        states = [None, {'listening': False, 'hearing': False, 'pages': 0}, {'listening': False, 'pages': 1},
                  {'listening': True, 'hearing': False}, {'listening': True, 'hearing': True}]
        self.assertEqual([t.mic_look(s) for s in states], ['down', 'off', 'off', 'listening', 'hearing'])

    def test_icon_per_look(self):
        for look in ('down', 'off', 'listening', 'hearing'):
            image = t.mic_icon(look, 30)
            self.assertEqual(image.size, (30, 30))
            self.assertIsNotNone(image.getbbox())
