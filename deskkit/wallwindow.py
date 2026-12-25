"""The borderless browser windows (WebView2 through pywebview) that the walls and the site window live in.

These functions take a pywebview window, or the handle of one, and put right what such a window gets wrong by
itself. They are safe to call from the helper's own thread, and do nothing while the window is not up yet.
"""
import ctypes as c
import ctypes.wintypes
import os
from pathlib import Path
import threading
import time

# Start-up arguments for the browser inside, set in WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS before pywebview is
# imported. Sound and video start without a click; the microphone is given without a prompt at every start.
AUTOPLAY = '--autoplay-policy=no-user-gesture-required'
MICROPHONE = '--use-fake-ui-for-media-stream'

# Every wall window (the market wall, the stream wall and the site window) shares one browser: one browser
# process, one GPU process, one network, audio and storage service, instead of a full set for each program
# (about 150-300 MB each). WebView2 only lets a second program join a running browser when the profile
# folder, the start-up arguments and the DPI awareness are all the same; with any of them different the
# second window fails to start (0x8007139F), so they all come from here. The folder is the site window's
# profile, so its sign-in is kept.
DATA = Path(os.environ.get('LOCALAPPDATA') or Path(__file__).resolve().parent.parent) / 'PepsiWallSite'
ARGUMENTS = f'{MICROPHONE} {AUTOPLAY}'
FAILURES = Path(__file__).resolve().parent.parent / 'wall-browser.log'  # what died in the browser, when and why


def shared_browser():
    """Call before pywebview is imported; pass what it returns to webview.start(..., **shared_browser())."""
    c.windll.user32.SetProcessDpiAwarenessContext(c.c_void_p(-4))  # per-monitor v2; harmless when already set
    os.environ['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'] = ARGUMENTS
    DATA.mkdir(parents=True, exist_ok=True)
    untap_requests()
    revive_pages()
    return dict(private_mode=False, storage_path=str(DATA))


def untap_requests():
    """Stop pywebview from watching every request its windows make. Once a window is up, pywebview subscribes
    to WebResourceRequested (for every address) and WebResourceResponseReceived, only to fill its
    request_sent and response_received events, which nothing here uses. The second one is built on the
    browser's DevTools network log, and that log keeps a record of every request the page has made for as
    long as the page lives: the stream wall's page (an HLS segment every few seconds per tile, a state poll
    every 1.5 s) grew past 5 GB in two days, and the YouTube players' process by about 2 GB an hour. Each
    request also made a round trip into Python. So both are taken off again as soon as pywebview has set
    them up. Safe to call more than once."""
    from webview.platforms import edgechromium
    chrome = edgechromium.EdgeChrome
    if getattr(chrome.on_webview_ready, 'untapped', False):
        return
    ready = chrome.on_webview_ready

    def on_webview_ready(self, sender, args):
        ready(self, sender, args)
        core = sender.CoreWebView2 if args.IsSuccess else None
        if core is None:
            return
        try:
            core.WebResourceResponseReceived -= self.on_web_resource_response
            core.WebResourceRequested -= self.on_web_resource_request
            core.RemoveWebResourceRequestedFilter('*', edgechromium.CoreWebView2WebResourceContext.All)
        except Exception:
            pass  # a pywebview that no longer sets these up
    on_webview_ready.untapped = True
    chrome.on_webview_ready = on_webview_ready


def note_failure(text):
    """One line in FAILURES. The file is started afresh once it is large."""
    try:
        mode = 'w' if FAILURES.exists() and FAILURES.stat().st_size > 200_000 else 'a'
        with open(FAILURES, mode, encoding='utf-8') as file:
            file.write(time.strftime('%Y-%m-%d %H:%M:%S ')+text+'\n')
    except OSError:
        pass


def cure(kind):
    """What to do about a browser process that failed (the name of its CoreWebView2ProcessFailedKind): load the
    page again, close the window (each program starts afresh from there), or nothing: the browser replaces
    its GPU and service processes itself, and a page that only hangs may recover (the wall watches for that)."""
    return {'RenderProcessExited': 'reload', 'BrowserProcessExited': 'close'}.get(kind)


RETRIES = (1, 2, 5, 15, 30)  # seconds before each new try at a page that keeps dying; the last one repeats


def retry(tries, since):
    """Which try this is and how long to wait before it, after so many tries, the last one so many seconds ago.
    On a PC short of CPU a page can die two or three times while it starts and then stay up, so the first tries
    come quickly (a flat half minute left the music window blank, 2026-12-24). A minute of peace starts afresh."""
    tries = 0 if since > 60 else tries
    return tries+1, RETRIES[min(tries, len(RETRIES)-1)]


def revive_pages():
    """Bring a page back when the process that draws it dies. The browser does not do that by itself: it raises
    ProcessFailed and leaves the window blank until somebody loads the page again, and pywebview does not
    listen (the market wall was black for hours on 2026-12-23). Safe to call more than once."""
    from webview.platforms import edgechromium
    chrome = edgechromium.EdgeChrome
    if getattr(chrome.on_webview_ready, 'revives', False):
        return
    ready = chrome.on_webview_ready

    def on_webview_ready(self, sender, args):
        ready(self, sender, args)
        if not args.IsSuccess:
            return
        window, tries, last = self.pywebview_window, 0, float('-inf')

        def failed(_, what):
            nonlocal tries, last
            kind = str(what.ProcessFailedKind)
            try:
                why = f'{what.Reason}, exit code {what.ExitCode}'
            except Exception:
                why = 'no reason given'
            todo = cure(kind)
            note_failure(f'{window.title}: {kind} ({why}){": "+todo if todo else ""}')
            if not todo:
                return
            # Not from inside the event.
            wait = 1
            if todo == 'reload':
                tries, wait = retry(tries, time.monotonic()-last)
                last = time.monotonic()+wait  # peace is counted from the new try, not from the crash
            again = threading.Timer(wait, reload if todo == 'reload' else window.destroy, (window,) if todo == 'reload' else ())
            again.daemon = True
            again.start()
        sender.CoreWebView2.ProcessFailed += failed
    on_webview_ready.revives = on_webview_ready.untapped = True
    chrome.on_webview_ready = on_webview_ready


def reload(window):
    """Load a window's page again, also when the process that drew it is gone. Does not wait for it."""
    def apply():
        core = window.native.browser.webview.CoreWebView2
        if core is not None:
            core.Reload()
    try:
        from System import Action
        window.native.BeginInvoke(Action(apply))  # on the window's own thread
    except Exception:
        pass  # the window is not up, or is closing

_user = c.windll.user32
_user.FindWindowExW.restype = c.c_void_p
_user.FindWindowExW.argtypes = [c.c_void_p, c.c_void_p, c.c_wchar_p, c.c_wchar_p]
_user.GetWindowRect.argtypes = [c.c_void_p, c.POINTER(c.wintypes.RECT)]
_user.SetWindowPos.argtypes = [c.c_void_p, c.c_void_p, c.c_int, c.c_int, c.c_int, c.c_int, c.c_uint]
_user.GetWindowLongPtrW.restype = _user.SetWindowLongPtrW.restype = c.c_ssize_t
_user.GetWindowLongPtrW.argtypes = [c.c_void_p, c.c_int]
_user.SetWindowLongPtrW.argtypes = [c.c_void_p, c.c_int, c.c_ssize_t]
_user.ShowWindow.argtypes = [c.c_void_p, c.c_int]

NOMOVE, NOZORDER, NOACTIVATE = 0x0002, 0x0004, 0x0010


def handle(window):
    """The Windows handle of a pywebview window, or None while it is not up (or is closing)."""
    try:
        return window.native.Handle.ToInt64()
    except Exception:
        return None


def size(target):
    """Width and height of a window in screen pixels, or None."""
    box = c.wintypes.RECT()
    if not (target and _user.GetWindowRect(target, c.byref(box))):
        return None
    return box.right-box.left, box.bottom-box.top


def fill(window):
    """Keep the page as large as its window. At some starts the browser inside is left the size the window's
    inside had before its border was taken off, 22 pixels short on the right and 56 at the bottom, and it only
    catches up when the window next changes size. So when the two differ, the window is made one pixel
    smaller and put back, which is such a change. Returns True when it had to."""
    form = handle(window)
    if not form:
        return False
    browser = _user.FindWindowExW(_user.FindWindowExW(form, None, None, None), None, 'Chrome_WidgetWin_0', None)
    outer, inner = size(form), size(browser)
    if not (outer and inner) or (abs(outer[0]-inner[0]) <= 2 and abs(outer[1]-inner[1]) <= 2):
        return False
    for less in (1, 0):
        _user.SetWindowPos(form, None, 0, 0, outer[0]-less, outer[1]-less, NOMOVE | NOZORDER | NOACTIVATE)
    return True


def as_tool_window(target):
    """No button on the taskbar and no place in Alt+Tab. The style only takes while the window is hidden."""
    _user.ShowWindow(target, 0)
    _user.SetWindowLongPtrW(target, -20, (_user.GetWindowLongPtrW(target, -20) | 0x80) & ~0x40000)  # extended style: tool window, not app window
    _user.ShowWindow(target, 4)  # shown again without taking the keyboard


def economise(window, low):
    """Ask the browser inside a pywebview window to use as little memory as it can (low=True) or to go back
    to normal. Meant for a window that is out of sight: its caches are let go and what it keeps may be paged
    out, at the cost of a slower first moment when it is shown again. Its scripts keep running, so a page
    that waits for something (a call coming in) still hears it. Returns True once it has taken."""
    done = []
    def apply():
        from Microsoft.Web.WebView2.Core import CoreWebView2MemoryUsageTargetLevel as Level
        core = window.native.browser.webview.CoreWebView2
        if core is not None:  # None while the browser inside is still starting
            core.MemoryUsageTargetLevel = Level.Low if low else Level.Normal
            done.append(True)
    try:
        from System import Func, Type
        window.native.Invoke(Func[Type](apply))  # on the window's own thread
    except Exception:
        return False  # the window is not up yet, or is closing
    return bool(done)


def zoom(window, factor):
    """Set the page zoom of a pywebview window (1.0 = 100%), as Ctrl and the mouse wheel would. A smaller zoom
    gives the page a wider layout in the same window. Returns True once it has taken."""
    done = []
    def apply():
        view = window.native.browser.webview
        if view.CoreWebView2 is not None:  # None while the browser inside is still starting
            view.ZoomFactor = float(factor)
            done.append(True)
    try:
        from System import Func, Type
        window.native.Invoke(Func[Type](apply))  # on the window's own thread
    except Exception:
        return False  # the window is not up yet, or is closing
    return bool(done)


def run_script(window, script, wait=2000):
    """Run JavaScript in a pywebview window's page and return what it evaluates to (None when the window is
    not up, the script threw, or nothing came back within wait milliseconds). pywebview's own evaluate_js
    wraps the script in eval() and leans on an object it adds to the page; a site whose content policy
    forbids eval (most that sign you in) refuses both, so this hands the script to the browser as it is."""
    import json
    started = []
    def start():
        started.append(window.native.browser.webview.ExecuteScriptAsync(script))
    try:
        from System import Func, Type
        window.native.Invoke(Func[Type](start))  # on the window's own thread
        if started and started[0].Wait(wait):
            return json.loads(started[0].Result)
    except Exception:
        pass
    return None


def square(target):
    """Windows 11 gives a borderless window rounded corners and a hairline frame; take both away, so the page
    meets the panels around it squarely. (33: corner preference, 1 = square. 34: border colour, 0xFFFFFFFE = none.)"""
    for attribute, value in ((33, 1), (34, 0xFFFFFFFE)):
        c.windll.dwmapi.DwmSetWindowAttribute(c.c_void_p(target), attribute, c.byref(c.c_uint(value)), 4)
