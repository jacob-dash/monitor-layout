"""Bounded playlists, format choice, signed proxy links, and resolver caching."""
import concurrent.futures
import re
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from deskkit import streammedia as media  # noqa: E402


def feed(height, fps=30, audio='none'):
    return dict(url=f'https://manifest.googlevideo.com/{height}-{fps}.m3u8', height=height,
                width=height * 16 // 9, fps=fps, protocol='m3u8_native', vcodec='avc1.4d401f', acodec=audio)


def info():
    return dict(is_live=True, formats=[feed(360), feed(480, 60), feed(480), feed(720),
                dict(url='https://manifest.googlevideo.com/audio.m3u8', protocol='m3u8_native',
                     vcodec='none', acodec='mp4a.40.2', abr=128)])


class MediaLinks(unittest.TestCase):
    def test_only_google_video_https_is_allowed(self):
        for url in ('https://rr1.googlevideo.com/a', 'https://manifest.googlevideo.com:443/a'):
            self.assertTrue(media.allowed(url))
        for url in ('http://rr1.googlevideo.com/a', 'https://googlevideo.com.evil.test/a',
                    'https://localhost/a', 'https://rr1.googlevideo.com:8791/a',
                    'https://user@rr1.googlevideo.com/a', 'file:///etc/passwd'):
            self.assertFalse(media.allowed(url), url)

    def test_proxy_links_cannot_be_changed(self):
        from urllib.parse import parse_qs, urlsplit
        url = 'https://manifest.googlevideo.com/live.m3u8?x=1&y=2'
        query = parse_qs(urlsplit(media.media_url(url)).query)
        self.assertEqual(media.verified_url(query), url)
        query['url'] = ['https://manifest.googlevideo.com/other.m3u8']
        with self.assertRaises(ValueError):
            media.verified_url(query)


class Formats(unittest.TestCase):
    def test_resolution_cap_and_lower_frame_rate(self):
        video, audio = media.select_formats(info(), 480)
        self.assertEqual((video['height'], video['fps']), (480, 30))
        self.assertEqual(audio['abr'], 128)
        self.assertEqual(media.select_formats(info(), 360)[0]['height'], 360)

    def test_offline_or_incompatible_sources_need_original_player(self):
        for data in (dict(is_live=False, formats=info()['formats']), dict(is_live=True, formats=[]),
                     dict(is_live=True, formats=[feed(480)])):
            with self.assertRaises(ValueError):
                media.select_formats(data, 480)

    def test_master_keeps_separate_audio(self):
        with patch.object(media, 'resolve', return_value=media.select_formats(info(), 480)):
            master = media.master('12345678901', 480)
        self.assertIn('TYPE=AUDIO', master)
        self.assertIn('AUDIO="sound"', master)
        self.assertIn('RESOLUTION=853x480', master)
        self.assertEqual(master.count('/api/media?'), 2)


class Playlists(unittest.TestCase):
    base = 'https://manifest.googlevideo.com/live/index.m3u8'

    def test_trim_preserves_sequences_discontinuities_and_keys(self):
        text = '#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:5\n#EXT-X-MEDIA-SEQUENCE:100\n#EXT-X-DISCONTINUITY-SEQUENCE:2\n'
        text += '#EXT-X-KEY:METHOD=AES-128,URI="key.bin"\n#EXT-X-MAP:URI="init.mp4"\n'
        for i in range(20):
            if i == 5:
                text += '#EXT-X-DISCONTINUITY\n'
            text += f'#EXT-X-PROGRAM-DATE-TIME:2026-11-27T00:00:{i:02d}Z\n#EXTINF:5,\nseg{i}.ts\n'
        result = media.playlist(text, self.base)
        self.assertIn('#EXT-X-MEDIA-SEQUENCE:108\n', result)
        self.assertIn('#EXT-X-DISCONTINUITY-SEQUENCE:3\n', result)
        self.assertNotIn('00:00:07Z', result)
        self.assertIn('00:00:08Z', result)
        self.assertIn('#EXT-X-KEY:', result)
        self.assertIn('#EXT-X-MAP:', result)
        self.assertEqual(len([s for s in result.splitlines() if s and not s.startswith('#')]), 12)
        self.assertTrue(all(s.startswith('/api/media?') for s in result.splitlines() if s and not s.startswith('#')))
        self.assertEqual(len(re.findall('URI="/api/media', result)), 2)

    def test_finite_video_is_not_cut(self):
        text = '#EXTM3U\n' + ''.join(f'#EXTINF:5,\nseg{i}.ts\n' for i in range(20)) + '#EXT-X-ENDLIST\n'
        self.assertEqual(media.playlist(text, self.base).count('#EXTINF:'), 20)


class Caching(unittest.TestCase):
    def setUp(self):
        with media._lock:
            media._cache.clear()
            media._pending.clear()

    def test_quality_changes_reuse_the_resolver_result(self):
        with patch.object(media, 'extract', return_value=info()) as extract:
            self.assertEqual(media.resolve('12345678901', 360)[0]['height'], 360)
            self.assertEqual(media.resolve('12345678901', 720)[0]['height'], 720)
        self.assertEqual(extract.call_count, 1)

    def test_duplicate_requests_share_one_lookup(self):
        started, finish = threading.Event(), threading.Event()

        def extract(video):
            started.set()
            self.assertTrue(finish.wait(2))
            return info()

        with patch.object(media, 'extract', side_effect=extract) as lookup:
            with concurrent.futures.ThreadPoolExecutor(2) as pool:
                first = pool.submit(media.resolve, '12345678901', 480)
                self.assertTrue(started.wait(2))
                second = pool.submit(media.resolve, '12345678901', 360)
                finish.set()
                self.assertEqual(first.result()[0]['height'], 480)
                self.assertEqual(second.result()[0]['height'], 360)
        self.assertEqual(lookup.call_count, 1)

    def test_bad_source_is_briefly_cached_and_cache_is_bounded(self):
        with patch.object(media, 'extract', side_effect=ValueError('Offline')) as lookup:
            for _ in range(2):
                with self.assertRaises(ValueError):
                    media.resolve('12345678901', 480)
            self.assertEqual(lookup.call_count, 1)
        with patch.object(media, 'extract', return_value=info()):
            for i in range(20):
                media.resolve(f'{i:011d}', 480)
        self.assertEqual(len(media._cache), 16)

    def test_expired_links_can_be_renewed(self):
        with patch.object(media, 'extract', return_value=info()) as lookup:
            media.resolve('12345678901', 480)
            media.invalidate('12345678901')
            media.resolve('12345678901', 480)
        self.assertEqual(lookup.call_count, 2)


if __name__ == '__main__':
    unittest.main()
