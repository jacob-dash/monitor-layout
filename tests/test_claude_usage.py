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


if __name__ == '__main__':
    unittest.main()
