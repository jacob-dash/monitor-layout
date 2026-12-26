"""Watch the hand-over of a video from Firefox to the Video Viewer on the real screen, and time it.

    python tools/test_takeover.py --viewer <video_viewer.exe> --addon <add-on folder> --clip <video.mp4> [case ...]

A second copy of everything: the viewer on a spare port (--test: no one-copy rule, no music), a new Firefox
profile, the add-on with its ports changed, a page and video served from here. The owner's viewer, profile, Pause
key and Market Wall are not touched. It does put two small windows on the screen for some seconds per case, so it
waits until nobody has used the mouse or keyboard for a while (--idle). Everything it started is ended.

The clip must be orange (0xD08030) nearly all over; the page around the player is white. Needs numpy and dxcam. Not part of
check.py: it needs a screen, Firefox and mpv.
"""
import argparse
import ctypes
from ctypes import wintypes
import http.server
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time

ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
if '--unseen' not in sys.argv:
    import dxcam  # noqa: E402
    import numpy  # noqa: E402

VIEWER, HELPER, PAGE, MARIONETTE = 18798, 18797, 18080, 12828
FIREFOX = r'C:\Program Files\Mozilla Firefox\firefox.exe'
user32 = ctypes.windll.user32

PLAYER = '''<!doctype html><meta charset=utf-8><title>Takeover test</title>
<style>html,body{margin:0;background:#fff}body{height:3000px}#box{position:absolute;left:40px;top:40px;width:640px;height:360px;background:#000}
video{width:100%;height:100%;display:block;object-fit:contain}#full{position:absolute;right:8px;bottom:8px;width:60px;height:30px}
body.big #box{left:0;top:0;width:100vw;height:100vh}body.big video{object-fit:fill}</style>
<div id=box><video src=/clip.mp4 muted autoplay loop></video><button id=full>full</button></div>
<script>document.querySelector('video').loop=false;
function next(){history.pushState({},'','/watch?v='+Math.random());const v=document.querySelector('video');v.src='/clip.mp4?'+Math.random();v.play()}
full.onclick=()=>{window.pressed=performance.timeOrigin+performance.now();box.requestFullscreen()}</script>'''


class Site(http.server.ThreadingHTTPServer):
    daemon_threads = True
    clip = b''
    mode, delay = 'ok', 0.0  # what mpv's requests get: ok, missing (404) or never (no answer at all)

    def handle_error(self, *_):
        pass  # a browser or mpv that hung up


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *_):
        pass

    def do_GET(self):
        if self.path.split('?')[0] == '/clip.mp4':
            return self.video()
        if self.path.split('?')[0] not in ('/', '/other', '/watch'):
            return self.answer(404, b'', 'text/plain')
        body = PLAYER if self.path != '/other' else '<!doctype html><title>Other</title><body style="background:#fff">'
        return self.answer(200, body.encode(), 'text/html')

    def answer(self, code, body, kind, extra=()):
        self.send_response(code)
        for name, value in (('Content-Type', kind), ('Content-Length', str(len(body))), ('Cache-Control', 'no-store'), *extra):
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def video(self):
        site = self.server
        if not self.headers.get('Sec-Fetch-Dest'):  # only a browser sends that, so this is the player
            time.sleep(site.delay)
            if site.mode == 'missing':
                return self.answer(404, b'', 'text/plain')
            if site.mode == 'never':
                time.sleep(120)
                return None
        size = len(site.clip)
        asked = re.match(r'bytes=(\d+)-(\d*)', self.headers.get('Range') or '')
        first = int(asked[1]) if asked else 0
        last = min(int(asked[2]), size - 1) if asked and asked[2] else size - 1
        extra = [('Accept-Ranges', 'bytes')] + ([('Content-Range', f'bytes {first}-{last}/{size}')] if asked else [])
        try:
            return self.answer(206 if asked else 200, site.clip[first:last + 1], 'video/mp4', extra)
        except OSError:
            return None


class Browser:
    """Firefox through its own Marionette port."""

    def __init__(self, profile, bounds, unseen=False):
        prefs = {'marionette.port': MARIONETTE, 'browser.shell.checkDefaultBrowser': False, 'browser.aboutwelcome.enabled': False,
                 'datareporting.policy.dataSubmissionEnabled': False, 'datareporting.healthreport.uploadEnabled': False,
                 'termsofuse.bypassNotification': True, 'browser.preonboarding.enabled': False, 'app.update.auto': False, 'app.normandy.enabled': False,
                 'browser.startup.homepage_override.mstone': 'ignore', 'media.autoplay.default': 0,
                 'xpinstall.signatures.required': False, 'browser.startup.page': 0, 'toolkit.cosmeticAnimations.enabled': False,
                 # As in ordinary use: Marionette would switch the check for covered windows off.
                 'remote.prefs.recommended': False}
        (profile / 'user.js').write_text(''.join(f'user_pref({json.dumps(k)}, {json.dumps(v)});\n' for k, v in prefs.items()))
        self.profile = profile
        self.process = subprocess.Popen([FIREFOX, '-no-remote', '-profile', str(profile), '-marionette', *(['-headless'] if unseen else []), 'about:blank'],
                                        env={**os.environ, 'MOZ_REMOTE_ALLOW_SYSTEM_ACCESS': '1'},  # to press its toolbar button
                                        startupinfo=subprocess.STARTUPINFO(dwFlags=1, wShowWindow=4))  # SW_SHOWNOACTIVATE
        end = time.time() + 60
        while True:
            try:
                self.link = socket.create_connection(('127.0.0.1', MARIONETTE), 2)
                break
            except OSError:
                if time.time() > end:
                    raise
                time.sleep(0.3)
        self.link.settimeout(60)
        self.buffer, self.number = b'', 0
        self.read()
        self.pid = self.call('WebDriver:NewSession', {'capabilities': {'alwaysMatch': {'acceptInsecureCerts': True}}})['capabilities']['moz:processID']
        left, top, width, height = bounds
        self.call('WebDriver:SetWindowRect', {'x': left, 'y': top, 'width': width, 'height': height})

    def read(self):
        while b':' not in self.buffer:
            self.buffer += self.link.recv(65536)
        length, rest = self.buffer.split(b':', 1)
        while len(rest) < int(length):
            rest += self.link.recv(65536)
        self.buffer = rest[int(length):]
        return json.loads(rest[:int(length)])

    def call(self, name, args=None):
        self.number += 1
        text = json.dumps([0, self.number, name, args or {}]).encode()
        self.link.sendall(str(len(text)).encode() + b':' + text)
        while True:
            answer = self.read()
            if answer[1] == self.number:
                break
        if answer[2]:
            raise RuntimeError(f"{name}: {answer[2]['error']} {answer[2]['message']}")
        value = answer[3]
        return value.get('value', value) if isinstance(value, dict) else value

    def run(self, script, *args):
        return self.call('WebDriver:ExecuteScript', {'script': script, 'args': list(args), 'sandbox': None})

    def chrome(self, script):
        self.call('Marionette:SetContext', {'value': 'chrome'})
        try:
            return self.call('WebDriver:ExecuteScript', {'script': script, 'args': [], 'sandbox': 'system'})
        finally:
            self.call('Marionette:SetContext', {'value': 'content'})

    def press(self, wait=True):
        """The player's fullscreen button; the moment it reached the page, in seconds."""
        x, y = self.run('window.pressed=0;const r=document.getElementById("full").getBoundingClientRect();return [r.left+r.width/2,r.top+r.height/2]')
        self.call('WebDriver:PerformActions', {'actions': [{'type': 'pointer', 'id': 'mouse', 'parameters': {'pointerType': 'mouse'}, 'actions': [
            {'type': 'pointerMove', 'x': int(x), 'y': int(y), 'duration': 0}, {'type': 'pointerDown', 'button': 0}, {'type': 'pointerUp', 'button': 0}]}]})
        return self.run('return window.pressed') / 1000

    def window(self):
        """The video on the screen, physical pixels: left, top, right, bottom."""
        return [round(n) for n in self.run('''const r=document.querySelector('video').getBoundingClientRect(),d=devicePixelRatio;
            return [(mozInnerScreenX+r.left)*d,(mozInnerScreenY+r.top)*d,(mozInnerScreenX+Math.min(innerWidth,r.right))*d,(mozInnerScreenY+Math.min(innerHeight,r.bottom))*d]''')]

    def close(self):
        try:
            self.call('Marionette:Quit', {'flags': ['eForceQuit']})
        except Exception:  # noqa: BLE001
            pass
        try:
            self.process.wait(10)
        except subprocess.TimeoutExpired:
            pass
        # Only what runs on this profile: by the name of this run's own folder, which no other program has.
        folder = self.profile.parent.name
        assert folder.startswith('takeover-') and len(folder) > 12
        subprocess.run(['powershell', '-NoProfile', '-Command',
                        f"Get-CimInstance Win32_Process -Filter \"Name='firefox.exe'\" | ? {{ $_.CommandLine -like '*{folder}*' }} | % {{ Stop-Process -Id $_.ProcessId -Force }}"],
                       capture_output=True)


class Watch:
    """Every new picture of the screen: how bright the video's place in the page and the viewer's place are."""

    def __init__(self, camera, origin, page, viewer):
        self.camera, self.origin = camera, origin
        self.page, self.viewer = page, viewer
        self.frames, self.on = [], True
        self.thread = threading.Thread(target=self.look, daemon=True)
        self.thread.start()

    def spots(self, rect):
        # A grid over the whole place, leaving out the middle (the cover's text) and the last pixels.
        left, top, right, bottom = rect
        xs = numpy.linspace(left + 6, right - 7, 15).astype(int) - self.origin[0]
        ys = numpy.linspace(top + 6, bottom - 7, 11).astype(int) - self.origin[1]
        return [(y, x) for j, y in enumerate(ys) for i, x in enumerate(xs) if not (4 <= i <= 10 and j == 5)]

    def look(self):
        while self.on:
            picture = self.camera.grab()
            at = time.time()
            if picture is None:
                time.sleep(0.001)
                continue
            row = [at]
            for rect in (self.page, self.viewer):
                values = [picture[y, x].astype(int) for y, x in self.spots(rect) if 0 <= y < picture.shape[0] and 0 <= x < picture.shape[1]]
                # The brightest spot, and how much of it is the clip: orange, as nothing else here is.
                row += [max(int(value.max()) for value in values), sum(value[2] > 120 and value[2] - value[0] > 80 for value in values) / len(values)]
            self.frames.append(row)

    def stop(self):
        self.on = False
        self.thread.join()
        return self.frames

    def first(self, test, after):
        return next((row[0] for row in self.frames if row[0] >= after and test(row)), None)

    def until(self, test, seconds, after=0.0):
        end = time.time() + seconds
        while time.time() < end:
            found = self.first(test, after)
            if found:
                return found
            time.sleep(0.01)
        return None


def black(row):      # nothing of the video to be seen in the page
    return row[1] <= 40


def lit(row):        # the page shows its video
    return row[2] > 0.5  # it may have bars beside it


def picture(row):    # the viewer shows one
    return row[4] > 0.5  # it may have bars beside it


def dark(row):       # the viewer shows none
    return row[4] < 0.2


def idle_for(seconds):
    class Info(ctypes.Structure):
        _fields_ = [('size', wintypes.UINT), ('at', wintypes.DWORD)]
    info = Info(8, 0)
    said = False
    while True:
        user32.GetLastInputInfo(ctypes.byref(info))
        if (ctypes.windll.kernel32.GetTickCount() - info.at) & 0xffffffff >= seconds * 1000:
            return
        if not said:
            print('   waiting until nobody uses the PC', flush=True)
            said = True
        time.sleep(2)


def ms(at, start):
    return None if at is None else round((at - start) * 1000)


class Bench:
    def __init__(self, args):
        self.args = args
        self.folder = Path(tempfile.mkdtemp(prefix='takeover-'))
        self.browser = self.viewer = None
        self.site = Site(('127.0.0.1', PAGE), Handler)
        self.site.clip = Path(args.clip).read_bytes()
        threading.Thread(target=self.site.serve_forever, daemon=True).start()

    def start(self):
        left, top = (-30000, -30000) if self.args.unseen else self.args.at
        addon = self.folder / 'addon'
        shutil.copytree(self.args.addon, addon, ignore=shutil.ignore_patterns('.amo*', 'INSTALL.txt'))
        text = (addon / 'background.js').read_text('utf8')
        assert '127.0.0.1:8798' in text and '127.0.0.1:8797' in text
        (addon / 'background.js').write_text(text.replace(':8798', f':{VIEWER}').replace(':8797', f':{HELPER}'), 'utf8')
        home = self.folder / 'viewer'
        home.mkdir()
        shutil.copy(self.args.viewer, home / 'video_viewer_test.exe')
        (home / 'video-viewer.json').write_text(json.dumps({'topmost': not self.args.unseen, 'stay_open': True, 'hide_idle': True, 'follow_wall': False}))
        self.slot = [left + 1100, top, left + 1100 + self.args.slot[0], top + self.args.slot[1]]
        self.log = self.folder / 'viewer.log'
        self.viewer = subprocess.Popen([str(home / 'video_viewer_test.exe'), '--test', '--port', str(VIEWER), '--bounds', ','.join(map(str, self.slot))],
                                       env={**os.environ, 'PEPSI_DIR': str(home)}, stdout=self.log.open('w'), stderr=subprocess.STDOUT)
        profile = self.folder / 'profile'
        profile.mkdir()
        self.browser = Browser(profile, (0, 0, 1000, 800), self.args.unseen)
        self.browser.call('Addon:Install', {'path': str(addon), 'temporary': True})
        if self.args.unseen:
            return time.sleep(3)
        self.place()
        self.camera = dxcam.create(output_idx=self.args.output, output_color='BGR')
        self.origin = self.args.origin
        time.sleep(3)

    def handle(self):
        found = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
        def each(hwnd, _):
            pid, name = wintypes.DWORD(), ctypes.create_unicode_buffer(64)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            user32.GetClassNameW(hwnd, name, 64)
            if pid.value == self.browser.pid and name.value == 'MozillaWindowClass' and user32.IsWindowVisible(hwnd):
                found.append(hwnd)
            return True
        user32.EnumWindows(each, 0)
        return found[0]

    def place(self, dx=0, dy=0):
        left, top = self.args.at
        # Before the others, but never with the keyboard: somebody may be typing.
        for after in (-1,) if self.args.on_top else (-1, -2):  # HWND_TOPMOST, HWND_NOTOPMOST
            user32.SetWindowPos(wintypes.HWND(self.handle()), wintypes.HWND(after), left + dx, top + dy, 1080, 900, 0x0010)

    def viewer_state(self):
        import urllib.request
        request = urllib.request.Request(f'http://127.0.0.1:{VIEWER}/state', b'{}', {'Origin': 'moz-extension://test'})
        return json.load(urllib.request.urlopen(request, timeout=5))

    def begin(self, mode='ok', delay=2.5, big=False):
        """A fresh page with its video playing, watched."""
        self.site.mode, self.site.delay = mode, delay
        self.browser.call('WebDriver:Navigate', {'url': f'http://127.0.0.1:{PAGE}/'})
        if big:
            self.browser.run('document.body.classList.add("big")')
        end = time.time() + 15
        while not self.browser.run('const v=document.querySelector("video");return v.currentTime>1&&!v.paused'):
            assert time.time() < end, 'the page does not play'
            time.sleep(0.1)
        self.browser.run('document.activeElement.blur()')
        if self.args.unseen:
            return None
        self.rect = self.browser.window()
        self.watch = Watch(self.camera, self.origin, self.rect, self.slot)
        if not self.watch.until(lit, 5):
            seen = Path(tempfile.gettempdir()) / 'takeover-unseen.png'
            self.photo(seen)
            raise SystemExit(f'the video cannot be seen at {self.rect}: {self.watch.frames[-3:]}, see {seen}')

    def photo(self, path):
        from PIL import ImageGrab
        left, top = self.args.at
        ImageGrab.grab((left, top, left + 2100, top + 920), all_screens=True).save(path)

    def end(self):
        """The viewer closed and the page as at the start."""
        self.site.mode, self.site.delay = 'ok', 0
        if not self.args.unseen and self.watch.on:
            self.watch.stop()
        import urllib.request
        request = urllib.request.Request(f'http://127.0.0.1:{VIEWER}/stop', b'{}', {'Origin': 'moz-extension://test'})
        urllib.request.urlopen(request, timeout=10).read()
        time.sleep(1)

    def covered(self):
        return self.browser.run('const c=document.querySelector("[data-fill-browser-cover]");return !!c&&c.style.display==="flex"')

    def close(self):
        if self.browser:
            self.browser.close()
        if self.viewer:
            self.viewer.kill()
            self.viewer.wait()
        self.site.shutdown()
        if self.args.keep_log and hasattr(self, 'log'):
            shutil.copy(self.log, self.args.keep_log)
        for _ in range(20):
            shutil.rmtree(self.folder, ignore_errors=True)
            if not self.folder.exists():
                break
            time.sleep(0.3)


# ---- the cases: each returns its figures and what was wrong ----

def takeover(bench, big=False):
    """Press to the viewer's picture, press to a black page; then a second press hands it back."""
    wrong = []
    bench.begin(big=big)
    watch, browser = bench.watch, bench.browser
    pressed = browser.press()
    up = watch.until(picture, 10, pressed)
    dark_page = watch.until(black, 20, pressed)
    end = time.time() + 15
    while not bench.covered() and time.time() < end:
        time.sleep(0.05)
    taken = time.time()
    time.sleep(1.5)
    frames = list(watch.frames)
    if dark_page is None:
        wrong.append('the page never went black')
    else:
        seen = [row for row in frames if row[0] > dark_page and not black(row)]
        if seen:
            wrong.append(f'the video showed in the page again, {len(seen)} frames from {ms(seen[0][0], pressed)} ms')
    if up is None:
        wrong.append('no picture in the viewer')
    else:
        gone = [row for row in frames if row[0] > up and not picture(row)]
        if gone:
            wrong.append(f'the viewer lost its picture, {len(gone)} frames from {ms(gone[0][0], pressed)} ms')
    state = bench.viewer_state()
    if state['status'] != 'playing' or state['held']:
        wrong.append(f'the viewer did not take over: {state}')
    again = browser.press_key()
    back = watch.until(lit, 10, again)
    time.sleep(1)
    if back is None:
        wrong.append('the page did not get its picture back')
    late = [row for row in watch.frames if back and row[0] > back and not lit(row)]
    if late:
        wrong.append(f'the page went dark again after the hand-back, {len(late)} frames')
    if bench.covered() or browser.run('return document.querySelector("video").paused'):
        wrong.append('after the hand-back the page is covered or does not play')
    return {'press to picture': ms(up, pressed), 'press to black page': ms(dark_page, pressed),
            'page cover in place by': ms(taken, pressed), 'press to picture back in the page': ms(back, again)}, wrong


def called_off(bench):
    """A second press while mpv is still loading: the page is itself again and plays on."""
    wrong = []
    bench.begin(delay=8)
    pressed = bench.browser.press()
    dark_page = bench.watch.until(black, 1.5, pressed)
    time.sleep(max(0.0, 2 - (time.time() - pressed)))
    again = bench.browser.press_key()
    back = bench.watch.until(lambda row: lit(row) and dark(row), 5, again)
    if back is None:
        wrong.append('the page did not get its picture back')
    time.sleep(1.5)
    if back and any(not lit(row) for row in bench.watch.frames if row[0] > back):
        wrong.append('the page went dark again')
    return {'press to black page': ms(dark_page, pressed), 'second press to picture back': ms(back, again)}, wrong


def fails(bench):
    """mpv gets a 404: the page must have its picture back."""
    wrong = []
    bench.begin(mode='missing', delay=2)
    pressed = bench.browser.press()
    dark_page = bench.watch.until(black, 1.5, pressed)
    failed = given_back(bench)
    # The browser window is filled instead, so the video is somewhere else now.
    now = bench.browser.window()
    bench.watch.stop()
    bench.watch = Watch(bench.camera, bench.origin, now, bench.slot)
    if bench.watch.until(lit, 3) is None:
        wrong.append(f'the page stayed black at {now}: {bench.watch.frames[-1:]}')
        bench.photo(Path(tempfile.gettempdir()) / 'takeover-unseen.png')
    if bench.browser.run('return document.querySelector("video").paused'):
        wrong.append('the page does not play')
    return {'press to black page': ms(dark_page, pressed), 'given back after': ms(failed, pressed)}, wrong


def given_back(bench, seconds=60):
    """Waits until nothing covers the page any more, by the viewer or by itself."""
    end = time.time() + seconds
    while time.time() < end and (covers_shown() or bench.covered() or bench.viewer_state()['status'] in ('loading', 'playing')):
        time.sleep(0.05)
    at = time.time()
    time.sleep(1.5)
    return at


def never(bench):
    """mpv gets no answer at all: the page has its picture back once the viewer gives up."""
    wrong = []
    bench.begin(mode='never')
    pressed = bench.browser.press()
    dark_page = bench.watch.until(black, 1.5, pressed)
    back = given_back(bench, 120)
    now = bench.browser.window()
    bench.watch.stop()
    bench.watch = Watch(bench.camera, bench.origin, now, bench.slot)
    if bench.watch.until(lit, 3) is None:
        wrong.append('the page stayed black')
    if ms(back, pressed) > 35000:
        wrong.append('that took too long')
    if bench.browser.run('return document.querySelector("video").paused'):
        wrong.append('the page does not play')
    return {'press to black page': ms(dark_page, pressed), 'given back after': ms(back, pressed)}, wrong


def minimized(bench):
    """Firefox minimized while mpv loads, then brought back: nothing black is left on the desktop, and the hand-over ends well."""
    wrong = []
    bench.begin(delay=4)
    hwnd = wintypes.HWND(bench.handle())
    pressed = bench.browser.press()
    dark_page = bench.watch.until(black, 1.5, pressed)
    time.sleep(1)
    user32.ShowWindow(hwnd, 7)  # SW_SHOWMINNOACTIVE
    at = time.time()
    time.sleep(0.6)
    left_over = covers_shown()
    if left_over:
        wrong.append('a cover is left on the desktop')
    time.sleep(1)
    user32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE
    end = time.time() + 15
    while not bench.covered() and time.time() < end:
        time.sleep(0.05)
    time.sleep(1)
    if not black(bench.watch.frames[-1]):
        wrong.append('the page shows its video beside the viewer after the hand-over')
    if bench.viewer_state()['status'] != 'playing':
        wrong.append('the viewer did not take over')
    return {'press to black page': ms(dark_page, pressed), 'minimized at': ms(at, pressed)}, wrong


def pressed_minimized(bench):
    """Handed over with Firefox minimized (there is no picture to show, and nothing to cover)."""
    wrong = []
    bench.begin(delay=1)
    hwnd = wintypes.HWND(bench.handle())
    user32.ShowWindow(hwnd, 7)
    time.sleep(1)
    bench.browser.press_key()
    time.sleep(1)
    if covers_shown():
        wrong.append('a cover is on the desktop')
    time.sleep(6)
    if bench.viewer_state()['status'] != 'playing':
        wrong.append('the viewer did not take over')
    user32.ShowWindow(hwnd, 4)
    time.sleep(1)
    if not black(bench.watch.frames[-1]):
        wrong.append('the page shows its video beside the viewer')
    return {}, wrong


def covers_shown():
    hwnd = user32.FindWindowW('PepsiVideoCover', None)
    return bool(hwnd) and bool(user32.IsWindowVisible(wintypes.HWND(hwnd)))


def moved(bench):
    """The Firefox window moved and the page scrolled while mpv loads: the black goes along."""
    wrong = []
    bench.begin(delay=5)
    pressed = bench.browser.press()
    dark_page = bench.watch.until(black, 1.5, pressed)
    time.sleep(0.7)
    bench.place(0, 90)
    time.sleep(0.5)
    for what in ('moved', 'scrolled'):
        if what == 'scrolled':
            bench.browser.run('scrollTo(0,30)')
            time.sleep(0.5)
        bench.watch.stop()
        bench.watch = Watch(bench.camera, bench.origin, bench.browser.window(), bench.slot)
        bench.browser.run('document.body.style.background="#fffffe"')  # something new to photograph
        time.sleep(0.6)
        if dark_page and (not bench.watch.frames or not black(bench.watch.frames[-1])):
            wrong.append(f'{what}: the video can be seen in the page')
        if bench.watch.frames and not picture(bench.watch.frames[-1]):
            wrong.append(f'{what}: the viewer lost its picture')
    bench.place()
    return {'press to black page': ms(dark_page, pressed)}, wrong


def other_tab(bench):
    """Another tab chosen while mpv loads: no black patch on it."""
    wrong = []
    bench.begin(delay=5)
    browser = bench.browser
    pressed = browser.press()
    dark_page = bench.watch.until(black, 1.5, pressed)
    time.sleep(0.7)
    first = browser.call('WebDriver:GetWindowHandle')
    other = browser.call('WebDriver:NewWindow', {'type': 'tab', 'focus': True})['handle']
    at = time.time()
    clear = bench.watch.until(lambda row: row[1] > 240, 4, at - 0.5) if dark_page else at  # that page is white
    if clear is None:
        wrong.append('the other tab stayed black')
    time.sleep(0.5)
    if covers_shown():
        wrong.append('the cover is over another tab')
    browser.call('WebDriver:SwitchToWindow', {'handle': other})
    browser.call('WebDriver:CloseWindow')
    browser.call('WebDriver:SwitchToWindow', {'handle': first})
    return {'press to black page': ms(dark_page, pressed), 'other tab clear after': ms(clear, at)}, wrong


def browser_gone(bench):
    """The tab closed while mpv loads: nothing black is left."""
    wrong = []
    bench.begin(delay=5)
    browser = bench.browser
    keep = browser.call('WebDriver:NewWindow', {'type': 'tab', 'focus': False})['handle']
    browser.press()
    time.sleep(1.5)
    browser.call('WebDriver:CloseWindow')
    browser.call('WebDriver:SwitchToWindow', {'handle': keep})
    time.sleep(1.5)
    if covers_shown():
        wrong.append('a cover is left')
    return {}, wrong


def viewer_killed(bench):
    """The viewer dies while its cover is up: its windows go with it, and the page plays on."""
    wrong = []
    bench.begin(delay=8)
    pressed = bench.browser.press()
    dark_page = bench.watch.until(black, 1.5, pressed)
    time.sleep(1)
    bench.viewer.kill()
    at = time.time()
    back = bench.watch.until(lit, 5, at)
    if dark_page and back is None:
        wrong.append('the page stayed black')
    bench.end = bench.watch.stop
    return {'press to black page': ms(dark_page, pressed), 'picture back after': ms(back, at)}, wrong


# ---- without a screen (--unseen): a browser that draws nothing and a viewer beyond the edge. The page's own state. ----

def free(bench, what, wrong, playing=True):
    """The page is the owner's: nothing covers it, stops it or makes it fill the window."""
    page = bench.browser.run('''const v=document.querySelector("video"),c=document.querySelector("[data-fill-browser-cover]");
        return {covered:!!c, filled:document.documentElement.className.includes("pepsi-window-player"), playing:!!v&&!v.paused, time:v&&v.currentTime}''')
    if page['covered'] or page['filled'] or (playing and not page['playing']):
        wrong.append(f'{what}: the page is not free: {page}')


def viewer_plays(bench, what, wrong, session):
    first = bench.viewer_state()
    time.sleep(1)
    state = bench.viewer_state()
    if state['session'] != session or state['status'] != 'playing' or state['held'] or state['time'] <= first['time']:
        wrong.append(f'{what}: the viewer does not play on: {state}')


def leaves(how, after):
    """Another page while the viewer loads (or plays) the picked video, then a video picked on that one."""
    def case(bench):
        wrong = []
        bench.begin(delay=0.5 if after else 3)
        session = bench.viewer_state()['session'] + 1
        bench.browser.press()
        end = time.time() + 20
        while after and not bench.covered():
            assert time.time() < end, 'the viewer never took over'
            time.sleep(0.05)
        time.sleep(1)
        if how == 'within':
            bench.browser.run('next()')
        else:
            bench.browser.call('WebDriver:Navigate', {'url': f'http://127.0.0.1:{PAGE}/watch?v=two'})
        for wait in (0.7, 3, 9):
            time.sleep(wait)
            free(bench, f'{wait} s on', wrong)
        viewer_plays(bench, 'the page left', wrong, session)
        bench.browser.press()
        end = time.time() + 20
        while not bench.covered() and time.time() < end:
            time.sleep(0.05)
        if bench.viewer_state()['session'] != session + 1 or not bench.covered():
            wrong.append('the video picked on the next page did not go to the viewer')
        return {}, wrong
    return case


def back(bench):
    """Left while covered, and back with the browser's button: the page it kept is not black."""
    wrong = []
    bench.begin(delay=0.5)
    bench.browser.press()
    end = time.time() + 20
    while not bench.covered() and time.time() < end:
        time.sleep(0.05)
    bench.browser.run('window.kept=true')
    bench.browser.call('WebDriver:Navigate', {'url': f'http://127.0.0.1:{PAGE}/other'})
    time.sleep(1)
    bench.browser.call('WebDriver:Back')
    time.sleep(1)
    free(bench, 'back', wrong, playing=False)
    print('   (kept by the browser)' if bench.browser.run('return !!window.kept') else '   (loaded again, not kept)')
    return {}, wrong


def never_fills(bench):
    """No picture at all: the page plays on where it is."""
    wrong = []
    bench.begin(mode='never')
    bench.browser.press()
    time.sleep(32)
    free(bench, 'given back', wrong)
    return {}, wrong


UNSEEN = {'left_within_loading': leaves('within', False), 'left_within_playing': leaves('within', True), 'left_loading': leaves('load', False),
          'left_playing': leaves('load', True), 'back': back, 'never_fills': never_fills}

CASES = {'windowed': takeover, 'fullscreen': lambda bench: takeover(bench, True), 'called_off': called_off, 'fails': fails,
         'minimized': minimized, 'pressed_minimized': pressed_minimized, 'moved': moved, 'other_tab': other_tab,
         'browser_gone': browser_gone, 'never': never, 'viewer_killed': viewer_killed}


def press_key(self):
    """The toolbar button (its key), which is also the way to take a video back."""
    at = time.time()
    self.chrome('''const {ExtensionParent}=ChromeUtils.importESModule("resource://gre/modules/ExtensionParent.sys.mjs");
        const extension=ExtensionParent.GlobalManager.getExtension("fill-browser-video@local.pepsi");
        const {browserActionFor}=ExtensionParent.apiManager.global; browserActionFor(extension).triggerAction(window);''')
    return at


Browser.press_key = press_key


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--viewer', required=True)
    parser.add_argument('--addon', required=True)
    parser.add_argument('--clip', required=True)
    parser.add_argument('--times', type=int, default=1)
    parser.add_argument('--idle', type=int, default=60)
    parser.add_argument('--output', type=int, default=0, help='which screen, as dxcam numbers them')
    parser.add_argument('--origin', type=lambda text: [int(n) for n in text.split(',')], default=[0, 0], help='its top left corner')
    parser.add_argument('--at', type=lambda text: [int(n) for n in text.split(',')], default=[1500, 1000], help='where the two windows go')
    parser.add_argument('--slot', type=lambda text: [int(n) for n in text.split(',')], default=[960, 540], help="the viewer's size")
    parser.add_argument('--keep-log')
    parser.add_argument('--on-top', action='store_true', help='keep the page over other windows, on a PC in use')
    parser.add_argument('--unseen', action='store_true', help='nothing on the screen: only the cases about leaving the page')
    parser.add_argument('cases', nargs='*', default=[])
    args = parser.parse_args()
    bad = 0
    args.idle = 0 if args.unseen else args.idle
    idle_for(args.idle)
    bench = Bench(args)
    try:
        bench.start()
        cases = UNSEEN if args.unseen else CASES
        for name in args.cases or cases:
            for _ in range(args.times):
                idle_for(args.idle)
                figures, wrong = cases[name](bench)
                bench.end()
                bad += bool(wrong)
                print(f"{'FAILED' if wrong else 'ok    '} {name}: " + ', '.join(f'{key} {value} ms' for key, value in figures.items())
                      + ''.join(f'\n         {text}' for text in wrong), flush=True)
    finally:
        bench.close()
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
