"""The shared library: run with  python -m unittest discover tests  from the Pepsi folder. Needs no screen,
no network and none of the helpers running."""
import io
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from deskkit import app, registry, win  # noqa: E402
from deskkit.localserver import LocalHandler, origins  # noqa: E402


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
        self.assertIsNone(win.cover_on('Market Wall', self.write('End (Market Wall): cov')))

    def test_visible_is_not_covered(self):
        status = self.write('End (Market Wall): visible\nDelete (every monitor): visible\n')
        self.assertIs(win.cover_on('Market Wall', status), False)

    def test_a_cover_only_counts_while_the_privacy_helper_runs(self):
        status = self.write('End (Market Wall): covered\nDelete (every monitor): visible\n')
        self.assertEqual(win.cover_on('Market Wall', status), app.running(registry.MUTEX['privacy']))


if __name__ == '__main__':
    unittest.main()
