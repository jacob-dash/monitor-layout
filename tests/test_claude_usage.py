"""deskkit.claude_usage: parsing only, no network and no real sign-in."""
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from deskkit import claude_usage  # noqa: E402


class Limits(unittest.TestCase):
    def test_weekly_first_then_per_model(self):
        data = {'limits': [
            {'kind': 'weekly_scoped', 'percent': 22, 'severity': 'normal', 'resets_at': 'R',
             'scope': {'model': {'display_name': 'Fable'}}},
            {'kind': 'session', 'percent': 50},
            {'kind': 'weekly_all', 'percent': 15, 'severity': 'normal', 'resets_at': 'R'},
        ]}
        found = claude_usage.limits(data)
        self.assertEqual([(f['label'], f['percent']) for f in found], [('WEEK', 15), ('FABLE', 22)])

    def test_scoped_without_a_model_is_skipped(self):
        self.assertEqual(claude_usage.limits({'limits': [{'kind': 'weekly_scoped', 'percent': 5, 'scope': None}]}), [])

    def test_falls_back_to_seven_day(self):
        found = claude_usage.limits({'seven_day': {'utilization': 14.6, 'resets_at': 'R'}})
        self.assertEqual((found[0]['label'], found[0]['percent']), ('WEEK', 15))


class Token(unittest.TestCase):
    def write(self, oauth):
        path = Path(tempfile.mkdtemp()) / '.credentials.json'
        path.write_text(json.dumps({'claudeAiOauth': oauth}))
        return path

    def test_reads_a_current_token(self):
        path = self.write({'accessToken': 'abc', 'expiresAt': (time.time() + 600) * 1000})
        self.assertEqual(claude_usage.read_token(path), 'abc')

    def test_expired_token_asks_for_claude_code(self):
        path = self.write({'accessToken': 'abc', 'expiresAt': (time.time() - 600) * 1000})
        with self.assertRaises(claude_usage.UsageError):
            claude_usage.read_token(path)

    def test_missing_file(self):
        with self.assertRaises(claude_usage.UsageError):
            claude_usage.read_token(Path(tempfile.mkdtemp()) / 'none.json')


class Shared(unittest.TestCase):
    def test_the_deck_reads_what_the_strip_found(self):
        from datetime import datetime
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'limits.json'
            soon = datetime(2026, 12, 27, 15).astimezone()
            claude_usage.share(path, [dict(label='FABLE', percent=6, resets=soon.isoformat())], None, 5.0)
            self.assertEqual(json.loads(path.read_text()), dict(at=5.0, error=None, limits=[dict(name='Fable', left=94, resets='Sun 3 PM')]))
            claude_usage.share(path, None, 'Usage check offline', 0.0)  # nothing found yet
            self.assertEqual(json.loads(path.read_text())['limits'], [])
        self.assertEqual(claude_usage.reset_words(soon.isoformat(), soon), '3 PM')
        self.assertEqual(claude_usage.reset_words(None), '')


if __name__ == '__main__':
    unittest.main()
