"""The shared library: run with  python -m unittest discover tests  from the Pepsi folder. Needs no screen,
no network and none of the helpers running."""
import io
import sys
import tempfile
import unittest
import uuid
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from deskkit import app, registry, win  # noqa: E402
from deskkit.localserver import LocalHandler, origins  # noqa: E402


class AppWindow(unittest.TestCase):
    def test_titled_passes_over_explorer_stand_ins(self):
        # Explorer can hold a window with the same title (a tab proxy) that Windows names first.
        from deskkit import appwindow
        windows = {11: 'Windows.Internal.Shell.TabProxyWindow', 12: 'WindowsForms10.Window.8.app.0', 13: 'Other'}
        order = [11, 12, 13]
        def next_after(parent, after, cls, title):
            index = order.index(after) + 1 if after else 0
            return order[index] if index < len(order) else None
        def class_of(window, buffer, size):
            buffer.value = windows[window]
            return len(buffer.value)
        with patch.object(appwindow._user, 'FindWindowExW', side_effect=next_after),                 patch.object(appwindow._user, 'GetClassNameW', side_effect=class_of),                 patch.object(appwindow._user, 'IsWindowVisible', side_effect=lambda window: window == 12):
            self.assertEqual(appwindow.titled('Market Wall'), 12)
        with patch.object(appwindow._user, 'FindWindowExW', side_effect=lambda *args: 11 if not args[1] else None),                 patch.object(appwindow._user, 'GetClassNameW', side_effect=class_of):
            self.assertIsNone(appwindow.titled('Market Wall'))

    def test_restore_is_cloaked_until_positioned_even_if_positioning_fails(self):
        from deskkit import appwindow
        events = []
        def attribute(window, key, value, size):
            events.append((key, value._obj.value))
            return 0
        with patch.object(appwindow._user, 'IsIconic', return_value=True), \
                patch.object(appwindow._dwm, 'DwmSetWindowAttribute', side_effect=attribute), \
                patch.object(appwindow, '_lay_over', side_effect=lambda *args: events.append('position') or True):
            self.assertTrue(appwindow.lay_over(1, (100, 100, 800, 600)))
            self.assertEqual(events, [(13, 1), (3, 1), 'position', (13, 0), (3, 0)])
        events.clear()
        with patch.object(appwindow._user, 'IsIconic', return_value=True), \
                patch.object(appwindow._dwm, 'DwmSetWindowAttribute', side_effect=attribute), \
                patch.object(appwindow, '_lay_over', side_effect=RuntimeError('position failed')):
            with self.assertRaises(RuntimeError):
                appwindow.lay_over(1, (100, 100, 800, 600))
            self.assertEqual(events[-2:], [(13, 0), (3, 0)])

    def test_a_placed_window_that_is_no_longer_above_the_others_is_put_back(self):
        from deskkit import appwindow
        box = (100, 100, 800, 600)
        for extended, orders in ((0, [-2, -1]), (8, [])):
            with patch.object(appwindow, 'outline', return_value=box), \
                    patch.object(appwindow, '_region', return_value=None), \
                    patch.object(appwindow._user, 'IsIconic', return_value=False), \
                    patch.object(appwindow._user, 'IsZoomed', return_value=False), \
                    patch.object(appwindow._user, 'GetWindowLongPtrW', side_effect=lambda window, index: extended if index == -20 else 0), \
                    patch.object(appwindow._user, 'SetWindowPos') as move:
                self.assertTrue(appwindow._lay_over(1, box))
            self.assertEqual([c.args[1].value for c in move.call_args_list], [appwindow.c.c_void_p(n).value for n in orders])

    def test_a_parked_app_is_not_moved_again(self):
        from deskkit import appwindow
        with patch.object(appwindow, 'outline', return_value=(-32000, -32000, 800, 600)), \
                patch.object(appwindow._user, 'SetWindowPos') as move:
            appwindow.step_aside(1)
            move.assert_not_called()

    def test_a_program_is_known_by_its_file_name_inside_its_own_folder(self):
        from deskkit import appwindow
        starter = r'C:\Users\me\AppData\Local\exodus\Exodus.exe'
        self.assertTrue(appwindow.belongs(r'C:\Users\me\AppData\Local\exodus\app-26.10.21\Exodus.exe', starter))
        self.assertTrue(appwindow.belongs(r'c:\users\me\appdata\local\EXODUS\exodus.exe', starter))
        self.assertFalse(appwindow.belongs(r'C:\Users\me\Downloads\Exodus.exe', starter))
        self.assertFalse(appwindow.belongs(r'C:\Users\me\AppData\Local\exodus\Update.exe', starter))
        self.assertFalse(appwindow.belongs(r'C:\Users\me\AppData\Local\exodus-other\Exodus.exe', starter))
        self.assertFalse(appwindow.belongs('', starter))

    def test_a_program_that_is_not_installed_is_said_so(self):
        from deskkit import appwindow
        with tempfile.TemporaryDirectory() as folder, self.assertRaises(FileNotFoundError):
            appwindow.show_or_start(Path(folder) / f'{uuid.uuid4().hex}.exe')


class Registry(unittest.TestCase):
    def test_no_two_helpers_share_a_port_a_name_or_a_title(self):
        for table in (registry.PORTS, registry.MUTEX, registry.TITLES):
            values = list(table.values())
            self.assertEqual(len(values), len(set(values)), f'two entries collide in {table}')

    def test_no_title_ends_with_another(self):
        # The layout lock matches windows by the end of their title, so "X Market Wall" would be taken for the wall.
        titles = list(registry.TITLES.values())
        for one in titles:
            for other in titles:
                self.assertFalse(one != other and one.endswith(other), f'"{one}" ends with "{other}"')

    def test_ports_are_local_and_unprivileged(self):
        for port in registry.PORTS.values():
            self.assertTrue(1024 < port < 65536)


class OneCopy(unittest.TestCase):
    def test_a_second_copy_is_turned_away_until_the_first_lets_go(self):
        name = 'Local\\PepsiTest' + uuid.uuid4().hex
        self.assertFalse(app.running(name))
        first = app.single_instance(name)
        self.assertTrue(first)
        self.assertTrue(app.running(name))
        self.assertIsNone(app.single_instance(name))
        app.release(first)
        self.assertFalse(app.running(name))

    def test_a_crash_is_written_down_as_plain_text(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / 'error.log'
            try:
                raise ValueError('it broke')
            except ValueError:
                app.record_crash(log)
            text = log.read_text(encoding='utf-8')
            self.assertIn('ValueError: it broke', text)
            self.assertTrue(text.isascii())


class Request(LocalHandler):
    """A handler with headers and no socket, to ask it whom it trusts."""
    port = 8792

    def __init__(self, host, origin=None):
        self.headers = {'Host': host, **({'Origin': origin} if origin else {})}
        self.wfile = io.BytesIO()


class LocalOnly(unittest.TestCase):
    def test_its_own_pages_are_trusted(self):
        self.assertTrue(Request('localhost:8792').trusted())
        self.assertTrue(Request('127.0.0.1:8792', 'http://127.0.0.1:8792').trusted())

    def test_other_sites_and_rebound_names_are_refused(self):
        self.assertFalse(Request('localhost:8792', 'https://example.com').trusted())
        self.assertFalse(Request('evil.example:8792').trusted())
        self.assertFalse(Request('localhost:8791').trusted())  # the other wall's port
        self.assertFalse(Request('localhost:8792', 'null').trusted())

    def test_origins(self):
        self.assertEqual(origins(1234), {'http://localhost:1234', 'http://127.0.0.1:1234'})


class Covers(unittest.TestCase):
    def write(self, text):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        status = Path(folder.name) / 'MonitorPrivacy.status'
        status.write_text(text, encoding='utf-8')
        return status

    def test_no_file_means_no_cover(self):
        self.assertIs(win.cover_on('Market Wall', Path('no-such-folder') / 'none.status'), False)

    def test_a_half_written_file_is_not_an_answer(self):
        self.assertIsNone(win.cover_on('Market Wall', self.write('Hide wall (Market Wall): cov')))

    def test_visible_is_not_covered(self):
        status = self.write('Hide wall (Market Wall): visible\nHide all (every monitor): visible\n')
        self.assertIs(win.cover_on('Market Wall', status), False)

    def test_a_cover_only_counts_while_the_privacy_helper_runs(self):
        status = self.write('Hide wall (Market Wall): covered\nHide all (every monitor): visible\n')
        self.assertEqual(win.cover_on('Market Wall', status), app.running(registry.MUTEX['privacy']))


if __name__ == '__main__':
    unittest.main()
