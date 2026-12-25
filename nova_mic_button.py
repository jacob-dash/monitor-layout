"""Mouse Button 5 (the front side button, XButton2) switches Nova's listening
on and off, from any window.

Nova runs in the background session, so this asks her page, through the Market
Wall (deskkit/nova.py). When she is run on the desktop instead she claims a key
for it, F24, and a press of the mouse button becomes a press of that key.

While Nova is running the click is kept from every other program: the window
under the pointer never sees it, so a browser does not go forward a page.
While she is not running the button is an ordinary Forward button again, as
on any other PC. The button pressed with Shift, Ctrl, Alt or the
Windows key held is always left alone.

Run with pythonw. A second copy exits at once.
"""
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import queue
import sys
import threading
import time

from deskkit import app, nova, registry

NOVA_KEY = 0x87          # F24: "listen_hotkey" in Nova (plugins/hotkeys.py)
BUTTON = 2               # XButton2; 1 would be the other side button
LOG = Path(__file__).with_suffix('.log')

WH_MOUSE_LL = 14
WM_APP = 0x8000
WM_XBUTTONDOWN, WM_XBUTTONUP = 0x020B, 0x020C
MODIFIER_KEYS = (0x10, 0x11, 0x12, 0x5B, 0x5C)   # Shift, Ctrl, Alt, both Windows keys


class MSLLHOOKSTRUCT(c.Structure):
    _fields_ = [('pt', w.POINT), ('mouseData', w.DWORD), ('flags', w.DWORD),
                ('time', w.DWORD), ('dwExtraInfo', c.c_size_t)]


LRESULT = c.c_ssize_t
HOOKPROC = c.WINFUNCTYPE(LRESULT, c.c_int, w.WPARAM, w.LPARAM)


def log(text):
    try:
        if LOG.exists() and LOG.stat().st_size > 200_000:
            LOG.write_text('')
        with LOG.open('a', encoding='utf-8') as f:
            f.write(time.strftime('%Y-%m-%d %H:%M:%S ') + text.rstrip() + '\n')
    except OSError:
        pass


def main():
    if sys.platform != 'win32':
        raise SystemExit('Windows only')
    user = c.WinDLL('user32', use_last_error=True)
    kernel = c.WinDLL('kernel32', use_last_error=True)
    kernel.GetModuleHandleW.argtypes = [w.LPCWSTR]
    kernel.GetModuleHandleW.restype = w.HMODULE
    user.SetWindowsHookExW.argtypes = [c.c_int, HOOKPROC, w.HINSTANCE, w.DWORD]
    user.SetWindowsHookExW.restype = w.HHOOK
    user.CallNextHookEx.argtypes = [w.HHOOK, c.c_int, w.WPARAM, w.LPARAM]
    user.CallNextHookEx.restype = LRESULT
    user.UnhookWindowsHookEx.argtypes = [w.HHOOK]
    user.RegisterHotKey.argtypes = [w.HWND, c.c_int, w.UINT, w.UINT]
    user.UnregisterHotKey.argtypes = [w.HWND, c.c_int]
    user.GetMessageW.argtypes = [c.POINTER(w.MSG), w.HWND, w.UINT, w.UINT]
    user.GetMessageW.restype = c.c_int
    user.PostThreadMessageW.argtypes = [w.DWORD, w.UINT, w.WPARAM, w.LPARAM]
    user.GetAsyncKeyState.argtypes = [c.c_int]
    user.GetAsyncKeyState.restype = c.c_short
    user.keybd_event.argtypes = [w.BYTE, w.BYTE, w.DWORD, c.c_size_t]

    mutex = app.single_instance(registry.MUTEX['nova_mic_button'])
    if not mutex:
        return

    thread = kernel.GetCurrentThreadId()
    kept = False   # the press was kept from the window, so its release is too

    def nova_has_her_key():
        """Nova runs on the desktop exactly when her key is taken: claiming it fails."""
        if user.RegisterHotKey(None, 1, 0x4000, NOVA_KEY):
            user.UnregisterHotKey(None, 1)
            return False
        return True

    there = threading.Event()   # her page can be asked; the hook cannot wait to find out
    presses = queue.SimpleQueue()

    def follow():
        while True:
            (there.clear if nova.listening(10) is None else there.set)()
            time.sleep(3)

    def switch():
        while True:
            presses.get()
            on = nova.listening()
            if on is None or not nova.listen(not on):
                log('not switched: her page or the Market Wall is not up')
            time.sleep(0.5)   # until she has switched, so the next press sees it

    def on_mouse(code, message, lparam):
        # Windows waits on this for every mouse event, so it only decides and
        # leaves the key press to the loop below.
        nonlocal kept
        if code == 0 and message in (WM_XBUTTONDOWN, WM_XBUTTONUP):
            info = c.cast(lparam, c.POINTER(MSLLHOOKSTRUCT)).contents
            if info.mouseData >> 16 == BUTTON:
                if message == WM_XBUTTONUP:
                    if kept:
                        kept = False
                        return 1
                elif (not any(user.GetAsyncKeyState(k) & 0x8000 for k in MODIFIER_KEYS)
                      and (there.is_set() or nova_has_her_key())):
                    kept = True
                    user.PostThreadMessageW(thread, WM_APP, 0, 0)
                    return 1
        return user.CallNextHookEx(None, code, message, lparam)

    proc = HOOKPROC(on_mouse)
    hook = user.SetWindowsHookExW(WH_MOUSE_LL, proc, kernel.GetModuleHandleW(None), 0)
    if not hook:
        raise c.WinError(c.get_last_error())
    for work in (follow, switch):
        threading.Thread(target=work, daemon=True).start()
    try:
        log('started; Mouse Button 5 is Nova\'s mic button while she runs')
        message = w.MSG()
        while True:
            result = user.GetMessageW(c.byref(message), None, 0, 0)
            if result == -1:
                raise c.WinError(c.get_last_error())
            if result == 0:
                break
            if message.message == WM_APP and not nova_has_her_key():
                presses.put(None)
            elif message.message == WM_APP:
                user.keybd_event(NOVA_KEY, 0, 0, 0)        # down
                user.keybd_event(NOVA_KEY, 0, 0x0002, 0)   # and up
    finally:
        user.UnhookWindowsHookEx(hook)
        app.release(mutex)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        import traceback
        log(traceback.format_exc())
        raise
