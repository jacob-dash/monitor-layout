"""Provider boundary and crop tests; never sends screenshots to a provider."""
import io
import json
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from PIL import Image
import screen_translate as screen


class Translation(unittest.TestCase):
    def setUp(self):
        self.image = Image.new('RGB', (80, 40), 'white')

    def test_reverse_drag_clips_to_screen_and_rejects_tiny_selection(self):
        self.assertEqual(screen.selection_box((90, 50), (-5, 10), (80, 40)), (0, 10, 80, 40))
        self.assertIsNone(screen.selection_box((0, 0), (1, 30), (80, 40)))

    def test_local_request_contains_image_and_target_language(self):
        response = io.BytesIO(json.dumps({'message': {'content': ' Bonjour '}}).encode())
        with patch.object(screen.urllib.request, 'urlopen', return_value=response) as call:
            result = screen.translate(self.image, dict(screen.DEFAULTS, target='French'))
        body = json.loads(call.call_args.args[0].data)
        self.assertIn('French', body['messages'][0]['content'])
        self.assertEqual(len(body['messages'][0]['images']), 1)
        self.assertEqual(result, 'Bonjour')

    def test_local_error_does_not_fall_back_to_cloud(self):
        with patch.object(screen.urllib.request, 'urlopen', side_effect=OSError('offline')), \
                patch.object(screen.subprocess, 'run') as cloud:
            with self.assertRaisesRegex(RuntimeError, 'Local translation failed'):
                screen.translate(self.image, screen.DEFAULTS)
            cloud.assert_not_called()

    def test_claude_only_has_read_access_and_temporary_crop_is_removed(self):
        observed = []
        def run(command, **kwargs):
            observed.append(Path(kwargs['cwd']))
            self.assertTrue((observed[0] / 'selection.png').exists())
            self.assertEqual(command[command.index('--tools') + 1], 'Read')
            self.assertIn('--no-session-persistence', command)
            return subprocess.CompletedProcess(command, 0, '{"result":"Hello"}', '')
        with patch.object(screen.shutil, 'which', return_value='claude.exe'), \
                patch.object(screen.subprocess, 'run', side_effect=run):
            self.assertEqual(screen.translate(self.image, dict(screen.DEFAULTS, provider='Claude (signed-in CLI)')), 'Hello')
        self.assertFalse(observed[0].exists())


if __name__ == '__main__':
    unittest.main()
