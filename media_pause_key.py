"""Map the physical Pause key to play/pause in LibreWolf only, without changing focus.

The key is taken system-wide, so no other window ever sees it. A video open in
LibreWolf is toggled through the Fill Browser Video add-on, which asks this
helper for key presses over a local connection and acts on the video element
itself. Otherwise LibreWolf's own Windows media session is told to pause (if it
is playing) or play. No media key is sent: Windows would hand that to whichever
app it considers current (the Stream Wall, Discord, Spotify...), and when
LibreWolf has nothing to play, nothing else is touched.
"""
import ctypes as c
from ctypes import wintypes as w
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import sys
import threading
import time

from deskkit import app, registry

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


# Runs in one long-lived hidden PowerShell so a press does not wait for it to
# start. It reads a line per press and answers with one line of JSON.
SESSION_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Await($op, $type) { $t = $asTask.MakeGenericMethod($type).Invoke($null, @($op)); if (-not $t.Wait(3000)) { throw 'timeout' }; $t.Result }
$mgrType = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType = WindowsRuntime]
$mgr = Await ($mgrType::RequestAsync()) $mgrType
# LibreWolf's media id is its install hash; its Start menu entry for private windows carries it.
$id = Get-StartApps | Where-Object { $_.AppID -like '*;PrivateBrowsingAUMID' -and $_.Name -like 'LibreWolf*' } | ForEach-Object { $_.AppID.Split(';')[0] } | Select-Object -First 1
if (-not $id) { [Console]::Out.WriteLine('{"error":"LibreWolf media id not found"}'); [Console]::Out.Flush(); exit 1 }
$match = '^' + [regex]::Escape($id) + '($|;)'
[Console]::Out.WriteLine((ConvertTo-Json -Compress @{ ready = $id })); [Console]::Out.Flush()
while ($null -ne ($line = [Console]::In.ReadLine())) {
  try {
    $mine = @($mgr.GetSessions() | Where-Object { $_.SourceAppUserModelId -match $match })
    $playing = @($mine | Where-Object { [string]$_.GetPlaybackInfo().PlaybackStatus -eq 'Playing' })
    $did = $false; $action = 'none'
    if ($line -eq 'status') {
      $action = 'status'
    } elseif ($playing.Count) {
      $action = 'pause'
      foreach ($s in $playing) { if (Await ($s.TryPauseAsync()) ([bool])) { $did = $true } }
    } elseif ($mine.Count) {
      $action = 'play'
      $did = Await ($mine[0].TryPlayAsync()) ([bool])
    }
    $out = @{ action = $action; did = [bool]$did; sessions = $mine.Count; playing = $playing.Count }
  } catch { $out = @{ error = [string]$_ } }
  [Console]::Out.WriteLine((ConvertTo-Json -Compress $out)); [Console]::Out.Flush()
}
"""


class LibreWolfSession:
    """Plays or pauses LibreWolf's Windows media session and nothing else."""

    def __init__(self):
        self.proc = None
        self.lock = threading.Lock()

    def _start(self):
        self.proc = subprocess.Popen(
            ['powershell', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
             '-Command', SESSION_SCRIPT],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding='utf-8', bufsize=1, creationflags=0x08000000)  # no window
        ready = self._read(30)
        if not ready or 'ready' not in ready:
            self._stop()
            raise RuntimeError(f'media session worker did not start: {ready}')
        log(f"LibreWolf media session worker ready (id {ready['ready']})")

    def _stop(self):
        if self.proc:
            try:
                self.proc.kill()
            except OSError:
                pass
        self.proc = None

    def _read(self, timeout):
        box = []
        reader = threading.Thread(target=lambda: box.append(self.proc.stdout.readline()), daemon=True)
        reader.start()
        reader.join(timeout)
        if not box or not box[0]:
            return None
        try:
            return json.loads(box[0])
        except ValueError:
            return {'error': box[0].strip()[:300]}

    def warm(self):
        with self.lock:
            try:
                if self.proc is None or self.proc.poll() is not None:
                    self._start()
            except Exception as error:
                log(f'LibreWolf media session worker: {error}')

    def send(self, command='toggle'):
        """The worker's answer, e.g. {'action': 'pause', 'did': True}, or {'error': ...}."""
        with self.lock:
            for attempt in (1, 2):
                try:
                    if self.proc is None or self.proc.poll() is not None:
                        self._start()
                    self.proc.stdin.write(command + '\n')
                    self.proc.stdin.flush()
                    answer = self._read(5)
                    if answer is not None:
                        return answer
                    self._stop()            # hung; a fresh one is started on the next try
                except Exception as error:
                    self._stop()
                    if attempt == 2:
                        return {'error': str(error)}
            return {'error': 'no answer'}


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
    user.RegisterHotKey.argtypes = [w.HWND, c.c_int, w.UINT, w.UINT]
    user.UnregisterHotKey.argtypes = [w.HWND, c.c_int]
    user.GetMessageW.argtypes = [c.POINTER(w.MSG), w.HWND, w.UINT, w.UINT]
    user.GetMessageW.restype = c.c_int
    mutex = app.single_instance(registry.MUTEX['pause_key'])
    if not mutex:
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
            log(f'started without the add-on link (port {PORT}: {error}); media session only')
        session = LibreWolfSession()
        threading.Thread(target=session.warm, daemon=True).start()
        Path(__file__).with_suffix('.status').write_text('Pause hotkey registered (LibreWolf only)\n')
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
                # Never the media key: Windows would pick the app. Only LibreWolf's
                # own session; with none, no other window is touched.
                why = 'add-on not connected' if handled is None else 'add-on has no video to toggle'
                answer = session.send('toggle')
                if answer.get('error'):
                    log(f"Pause: {why}; LibreWolf media session failed: {answer['error']}")
                elif answer.get('action') == 'none':
                    log(f'Pause: {why}; LibreWolf has no media session, nothing else touched')
                else:
                    log(f"Pause: {why}; LibreWolf media session {answer['action']}"
                        f"{'' if answer.get('did') else ' (refused)'}")
    finally:
        if registered:
            user.UnregisterHotKey(None, 1)
        app.release(mutex)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        import traceback
        log(traceback.format_exc())
        raise
