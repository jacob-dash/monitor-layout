"""Provider boundary, reply parsing, overlay and crop tests; never sends screenshots to a provider."""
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

REPLY = json.dumps({'source_language': 'Japanese', 'blocks': [
    {'box': [100, 100, 900, 400], 'original': 'こんにちは', 'translation': 'Hello'},
    {'box': [100, 500, 900, 900], 'original': '世界', 'translation': 'World'}]})


class Translation(unittest.TestCase):
    def setUp(self):
        self.image = Image.new('RGB', (80, 40), 'white')

    def test_reverse_drag_clips_to_screen_and_rejects_tiny_selection(self):
        self.assertEqual(screen.selection_box((90, 50), (-5, 10), (80, 40)), (0, 10, 80, 40))
        self.assertIsNone(screen.selection_box((0, 0), (1, 30), (80, 40)))

    def test_local_request_contains_image_target_json_and_keep_alive(self):
        response = io.BytesIO(json.dumps({'message': {'content': REPLY}}).encode())
        with patch.object(screen.urllib.request, 'urlopen', return_value=response) as call:
            result = screen.translate(self.image, dict(screen.DEFAULTS, target='French'))
        body = json.loads(call.call_args.args[0].data)
        self.assertIn('French', body['messages'][0]['content'])
        self.assertIn('0-1000', body['messages'][0]['content'])
        self.assertEqual(len(body['messages'][0]['images']), 1)
        self.assertEqual(body['keep_alive'], screen.KEEP_ALIVE)
        self.assertEqual(body['format'], 'json')
        self.assertEqual(result.text, 'Hello\n\nWorld')
        self.assertEqual(result.original, 'こんにちは\n\n世界')
        self.assertEqual(result.source, 'Japanese')
        self.assertEqual(result.provider, 'Local')
        self.assertEqual(result.blocks[0]['box'], (0.1, 0.1, 0.9, 0.4))

    def test_plain_text_reply_is_still_a_translation(self):
        response = io.BytesIO(json.dumps({'message': {'content': ' Bonjour '}}).encode())
        with patch.object(screen.urllib.request, 'urlopen', return_value=response):
            result = screen.translate(self.image, screen.DEFAULTS)
        self.assertEqual((result.text, result.blocks, result.source), ('Bonjour', [], ''))

    def test_broken_json_is_never_shown_as_the_translation(self):
        for raw in (REPLY[:-20], '```json\n' + REPLY[:60], '{', '{"source_language": "Japanese"}',
                    'Here you go: ' + REPLY[:80]):
            with self.assertRaisesRegex(RuntimeError, 'could not be read', msg=raw):
                screen.parse_reply(raw)
        for words in ('Bonjour', '{Exit} this way', '[Sign] Closed'):
            self.assertEqual(screen.parse_reply(words).text, words)

    def test_cut_off_local_answer_goes_to_claude_only_when_fallback_is_on(self):
        claude = subprocess.CompletedProcess([], 0, json.dumps({'type': 'result', 'result': REPLY}), '')
        for fallback in ('Off', 'On'):
            response = io.BytesIO(json.dumps({'message': {'content': REPLY[:-20]}}).encode())
            with patch.object(screen.urllib.request, 'urlopen', return_value=response), \
                    patch.object(screen.shutil, 'which', return_value='claude.exe'), \
                    patch.object(screen.subprocess, 'run', return_value=claude) as cloud:
                config = dict(screen.DEFAULTS, fallback=fallback)
                if fallback == 'Off':
                    with self.assertRaisesRegex(RuntimeError, 'could not be read'):
                        screen.translate(self.image, config)
                    cloud.assert_not_called()
                else:
                    result = screen.translate(self.image, config)
                    cloud.assert_called_once()
                    self.assertEqual((result.text, result.provider), ('Hello\n\nWorld', 'Claude (fallback)'))

    def test_local_error_does_not_fall_back_to_cloud(self):
        with patch.object(screen.urllib.request, 'urlopen', side_effect=OSError('offline')), \
                patch.object(screen.subprocess, 'run') as cloud:
            with self.assertRaisesRegex(RuntimeError, 'Local translation failed'):
                screen.translate(self.image, screen.DEFAULTS)
            cloud.assert_not_called()

    def test_fallback_goes_to_claude_only_when_turned_on(self):
        claude = subprocess.CompletedProcess([], 0, json.dumps({'type': 'result', 'result': REPLY}), '')
        with patch.object(screen.urllib.request, 'urlopen', side_effect=OSError('offline')), \
                patch.object(screen.shutil, 'which', return_value='claude.exe'), \
                patch.object(screen.subprocess, 'run', return_value=claude) as cloud:
            result = screen.translate(self.image, dict(screen.DEFAULTS, fallback='On'))
        cloud.assert_called_once()
        self.assertEqual(result.provider, 'Claude (fallback)')
        self.assertEqual(result.text, 'Hello\n\nWorld')

    def test_defaults_are_local_with_haiku_and_no_fallback(self):
        self.assertEqual(screen.DEFAULTS['provider'], 'Local (Ollama)')
        self.assertEqual(screen.DEFAULTS['claude_model'], 'haiku')
        self.assertEqual(screen.DEFAULTS['fallback'], 'Off')

    def test_claude_gets_no_tools_and_the_image_only_on_stdin(self):
        observed = []
        def run(command, **kwargs):
            folder = Path(kwargs['cwd'])
            observed.append(folder)
            self.assertEqual(list(folder.iterdir()), [])
            self.assertEqual(command[command.index('--tools') + 1], '')
            self.assertIn('--no-session-persistence', command)
            message = json.loads(kwargs['input'])
            image, text = message['message']['content']
            self.assertEqual(image['source']['media_type'], 'image/png')
            self.assertIn('in pixels of this 80x40 image', text['text'])
            out = '\n'.join([json.dumps({'type': 'system', 'tools': []}),
                             json.dumps({'type': 'result', 'is_error': False, 'result': 'Hello'})])
            return subprocess.CompletedProcess(command, 0, out, '')
        with patch.object(screen.shutil, 'which', return_value='claude.exe'), \
                patch.object(screen.subprocess, 'run', side_effect=run):
            result = screen.translate(self.image, dict(screen.DEFAULTS, provider='Claude (signed-in CLI)'))
        self.assertEqual(result.text, 'Hello')
        self.assertFalse(observed[0].exists())

    def test_claude_error_result_is_raised(self):
        out = json.dumps({'type': 'result', 'is_error': True, 'result': 'Not logged in'})
        with patch.object(screen.shutil, 'which', return_value='claude.exe'), \
                patch.object(screen.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1, out, '')):
            with self.assertRaisesRegex(RuntimeError, 'Not logged in'):
                screen.translate(self.image, dict(screen.DEFAULTS, provider='Claude (signed-in CLI)'))

    def test_claude_pixel_boxes_become_fractions(self):
        reply = json.dumps({'source_language': 'Korean', 'blocks': [
            {'box': [8, 4, 72, 36], 'original': '안녕', 'translation': 'Hi'}]})
        result = screen.parse_reply(reply, (80, 40))
        self.assertEqual(result.blocks[0]['box'], (0.1, 0.1, 0.9, 0.9))

    def test_reply_in_code_fence_with_bad_boxes_and_empty_blocks(self):
        reply = '```json\n' + json.dumps({'source_language': 'German', 'blocks': [
            {'box': 'nowhere', 'original': 'Hallo', 'translation': 'Hello'},
            {'box': [5, 5, 5, 5], 'original': 'Tschüss', 'translation': ''},
            {'original': '', 'translation': ''}, 'junk']}) + '\n```'
        result = screen.parse_reply(reply)
        self.assertEqual(result.text, 'Hello\n\nTschüss')
        self.assertEqual([b['box'] for b in result.blocks], [None, None])
        self.assertEqual(screen.parse_reply('{"source_language": "", "blocks": []}').text, screen.NO_TEXT)

    def test_other_box_shapes_are_understood(self):
        for box in ([[100, 200], [500, 800]], {'x0': 100, 'y0': 200, 'x1': 500, 'y1': 800},
                    {'x': 100, 'y': 200, 'width': 400, 'height': 600}):
            self.assertEqual(screen._box(box, (1000, 1000)), (0.1, 0.2, 0.5, 0.8), box)
        self.assertIsNone(screen._box({'q': 1}, (1000, 1000)))

    def test_large_images_are_shrunk_before_sending(self):
        big = Image.new('RGBA', (4000, 1000))
        small = screen.prepare(big)
        self.assertEqual(small.mode, 'RGB')
        self.assertEqual(max(small.size), screen.MAX_SIDE)

    def test_overlay_covers_the_box_and_keeps_the_size(self):
        image = Image.new('RGB', (400, 200), 'white')
        blocks = [dict(box=(0.1, 0.1, 0.9, 0.5), original='x', translation='A rather long translated sentence '
                       'that has to wrap over several lines'), dict(box=None, original='y', translation='z')]
        drawn = screen.render_overlay(image, blocks, 'English')
        self.assertEqual(drawn.size, image.size)
        self.assertNotEqual(drawn.getpixel((200, 60)), (255, 255, 255))
        self.assertEqual(drawn.getpixel((5, 190)), (255, 255, 255))

    def test_a_box_a_line_off_snaps_to_the_text_and_a_busy_area_keeps_it(self):
        from PIL import ImageDraw
        image = Image.new('L', (300, 200), 255)
        ImageDraw.Draw(image).rectangle((40, 80, 200, 110), fill=0)  # the "text"
        self.assertEqual(screen.snap_box(image, [40, 70, 200, 100]), [37, 77, 204, 114])
        noise = Image.effect_noise((300, 200), 120)
        self.assertEqual(screen.snap_box(noise, [40, 60, 200, 90]), [40, 60, 200, 90])

    def test_font_follows_the_target_script(self):
        self.assertTrue(screen.font_file('Japanese').endswith('YuGothM.ttc'))
        self.assertTrue(screen.font_file('English').endswith('segoeui.ttf'))


if __name__ == '__main__':
    unittest.main()
