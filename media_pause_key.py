"""Map the physical Pause key to play/pause, without changing focus.

A video open in LibreWolf is toggled through the Fill Browser Video add-on, which
asks this helper for key presses over a local connection and acts on the video
element itself. Anything else gets the Windows play/pause media key.
"""
import ctypes as c
from ctypes import wintypes as w
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import threading
import time

PORT = 8797
LOG = Path(__file__).with_suffix('.log')
POLL_SECONDS = 25


def log(text):
    try:
        if LOG.exists() and LOG.stat().st_size > 200_000:
            LOG.write_text('')
        with LOG.open('a', encoding='utf-8') as f:
            f.write(time.strftime('%Y-%m-%d %H:%M:%S ') + text.rstrip() + '\n')
    except OSError:
        pass


class Bridge:
    """Hands key presses to the add-on's waiting request and collects its answer."""

    def __init__(self):
        self.cv = threading.Condition()
        self.waiting = 0
        self.last_poll = 0.0
        self.seq = 0
        self.command = None
        self.taken = False
        self.result = None

    def next(self, timeout=POLL_SECONDS):
        """Called for the add-on: block until a key press, or return {} at timeout."""
        end = time.monotonic() + timeout
        with self.cv:
            self.waiting += 1
            try:
                while self.command is None or self.taken:
                    left = end - time.monotonic()
                    if left <= 0:
                        return {}
                    self.cv.wait(left)
                self.taken = True
                self.cv.notify_all()
                return {'id': self.command, 'command': 'toggle'}
            finally:
                self.waiting -= 1
                self.last_poll = time.monotonic()

    def done(self, command, handled):
        with self.cv:
            if command == self.command:
                self.result = bool(handled)
                self.cv.notify_all()

    def toggle(self):
        """True if the add-on toggled a video; False if the media key should be used."""
        with self.cv:
            # The add-on asks again right after each answer; allow for that gap.
            if not self.waiting and time.monotonic() - self.last_poll > 2:
                return None
            self.seq += 1
            self.command, self.taken, self.result = self.seq, False, None
            self.cv.notify_all()
            try:
                if not self.cv.wait_for(lambda: self.taken, 1.0):
                    return None
                # Once the add-on has the press, never also send the media key
                # on a slow answer: the two together would toggle twice.
                self.cv.wait_for(lambda: self.result is not None, 1.5)
                return True if self.result is None else self.result
            finally:
                self.command = None


def serve(bridge, port=PORT):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def log_message(self, *args):
            pass

        def answer(self, status, body=None, origin=None):
            data = json.dumps(body if body is not None else {}).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            if origin:
                self.send_header('Access-Control-Allow-Origin', origin)
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            # Only a browser extension may listen for key presses, not web pages.
            origin = self.headers.get('Origin', '')
            if not origin.startswith('moz-extension://'):
                self.answer(403)
                return
            try:
                length = min(int(self.headers.get('Content-Length') or 0), 65536)
                body = json.loads(self.rfile.read(length) or b'{}')
            except (ValueError, OSError):
                self.answer(400, origin=origin)
                return
            try:
                if self.path == '/next':
                    self.answer(200, bridge.next(), origin)
                elif self.path == '/result':
                    bridge.done(body.get('id'), body.get('handled'))
                    self.answer(200, origin=origin)
                elif self.path == '/log':
                    log('add-on: ' + str(body.get('text', ''))[:2000])
                    self.answer(200, origin=origin)
                else:
                    self.answer(404, origin=origin)
            except OSError:
                pass

    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def main():
    if sys.platform != 'win32':
        raise SystemExit('Windows only')
    user = c.WinDLL('user32', use_last_error=True)
    kernel = c.WinDLL('kernel32', use_last_error=True)
    kernel.CreateMutexW.argtypes = [c.c_void_p, w.BOOL, w.LPCWSTR]
    kernel.CreateMutexW.restype = w.HANDLE
    kernel.CloseHandle.argtypes = [w.HANDLE]
    user.RegisterHotKey.argtypes = [w.HWND, c.c_int, w.UINT, w.UINT]
    user.UnregisterHotKey.argtypes = [w.HWND, c.c_int]
    user.GetMessageW.argtypes = [c.POINTER(w.MSG), w.HWND, w.UINT, w.UINT]
    user.GetMessageW.restype = c.c_int
    user.keybd_event.argtypes = [w.BYTE, w.BYTE, w.DWORD, c.c_size_t]
    mutex = kernel.CreateMutexW(None, False, 'Local\\PepsiPauseMediaKey')
    if not mutex:
        raise c.WinError(c.get_last_error())
    if c.get_last_error() == 183:
        kernel.CloseHandle(mutex)
        return
    registered = False
    try:
        # MOD_NOREPEAT avoids toggling repeatedly while the key is held.
        if not user.RegisterHotKey(None, 1, 0x4000, 0x13):
            raise c.WinError(c.get_last_error())
        registered = True
        bridge = Bridge()
        try:
            serve(bridge)
            log(f'started; listening for the add-on on 127.0.0.1:{PORT}')
        except OSError as error:
            bridge = None
            log(f'started without the add-on link (port {PORT}: {error}); media key only')
        Path(__file__).with_suffix('.status').write_text('Pause media hotkey registered\n')
        message = w.MSG()
        while True:
            result = user.GetMessageW(c.byref(message), None, 0, 0)
            if result == -1:
                raise c.WinError(c.get_last_error())
            if result == 0:
                break
            if message.message == 0x0312 and message.wParam == 1:
                handled = bridge.toggle() if bridge else None
                if handled:
                    log('Pause: add-on toggled the browser video')
                    continue
                log('Pause: media key (' + ('add-on not connected' if handled is None
                                            else 'add-on has no video to toggle') + ')')
                # Let Windows route this to its current media session. No window
                # activation, browser keystrokes, or playback-state guessing.
                user.keybd_event(0xB3, 0, 0, 0)
                user.keybd_event(0xB3, 0, 0x0002, 0)
    finally:
        if registered:
            user.UnregisterHotKey(None, 1)
        kernel.CloseHandle(mutex)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        import traceback
        log(traceback.format_exc())
        raise
