"""Map the physical Pause key to Windows media play/pause, without changing focus."""
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import sys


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
        Path(__file__).with_suffix('.status').write_text('Pause media hotkey registered\n')
        message = w.MSG()
        while True:
            result = user.GetMessageW(c.byref(message), None, 0, 0)
            if result == -1:
                raise c.WinError(c.get_last_error())
            if result == 0:
                break
            if message.message == 0x0312 and message.wParam == 1:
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
        Path(__file__).with_suffix('.log').write_text(traceback.format_exc())
        raise
