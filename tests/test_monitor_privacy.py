"""The black-out covers (MessengerDock/MonitorPrivacy.cs): their order, checked by MessengerDock/check-privacy.ps1
with windows on a desktop of their own that is never shown. PEPSI_NO_WINDOWS=1 leaves those out (while a game is running)."""
import os
from pathlib import Path
import subprocess
import unittest

CHECK = Path(__file__).resolve().parent.parent / 'MessengerDock' / 'check-privacy.ps1'


class MonitorPrivacy(unittest.TestCase):
    def test_covers_keep_their_order_and_never_show_what_is_under_them(self):
        quiet = ['-NoWindows'] if os.environ.get('PEPSI_NO_WINDOWS') else []
        done = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(CHECK), *quiet],
                              capture_output=True, text=True, errors='replace', timeout=120)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)


if __name__ == '__main__':
    unittest.main()
