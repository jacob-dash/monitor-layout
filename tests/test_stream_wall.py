"""The Stream Wall's link reading, and the library's saving: run with  python -m unittest discover tests
from the Pepsi folder. Every link here is given a title, so nothing reaches the network."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import stream_wall as wall  # noqa: E402
from deskkit import store  # noqa: E402


class Links(unittest.TestCase):
    def setUp(self):
        kept = wall.fetch
        self.addCleanup(lambda: setattr(wall, 'fetch', kept))

        def no_network(url):
            raise AssertionError('a test reached for the network: ' + url)
        wall.fetch = no_network

    def test_youtube_links_in_every_shape(self):
        for link in ('https://www.youtube.com/watch?v=f39oHo6vFLg', 'youtu.be/f39oHo6vFLg', 'https://m.youtube.com/live/f39oHo6vFLg?feature=share',
                     'https://www.youtube.com/embed/f39oHo6vFLg', 'https://youtube.com/shorts/f39oHo6vFLg'):
            found = wall.resolve(link, 'A title')
            self.assertEqual((found['kind'], found['id'], found['title']), ('youtube', 'f39oHo6vFLg', 'A title'), link)
            self.assertEqual(found['url'], 'https://www.youtube.com/watch?v=f39oHo6vFLg')

    def test_a_youtube_link_without_a_video_is_refused(self):
        with self.assertRaises(ValueError):
            wall.resolve('https://www.youtube.com/watch?v=short', 'x')

    def test_twitch_and_kick_channels(self):
        self.assertEqual(wall.resolve('https://www.twitch.tv/SomeOne')['id'], 'someone')
        self.assertEqual(wall.resolve('kick.com/another', 'Named')['kind'], 'kick')
        self.assertEqual(wall.resolve('twitch.tv/SomeOne')['title'], 'SomeOne (Twitch)')

    def test_any_other_page_is_embedded_as_it_is(self):
        found = wall.resolve('example.com/live/cam')
        self.assertEqual((found['kind'], found['url'], found['title']), ('page', 'https://example.com/live/cam', 'example.com'))

    def test_words_are_not_a_link(self):
        with self.assertRaises(ValueError):
            wall.resolve('just some words')


class Saving(unittest.TestCase):
    def test_what_is_saved_comes_back_and_leaves_no_temporary_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'state.json'
            store.save_json(path, dict(version=3, symbols=['SPY']))
            self.assertEqual(store.load_json(path), dict(version=3, symbols=['SPY']))
            self.assertEqual([entry.name for entry in Path(folder).iterdir()], ['state.json'])

    def test_no_file_or_a_broken_one_is_nothing_saved(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'state.json'
            self.assertIsNone(store.load_json(path))
            path.write_text('{"half":', encoding='utf-8')
            self.assertIsNone(store.load_json(path))


if __name__ == '__main__':
    unittest.main()
