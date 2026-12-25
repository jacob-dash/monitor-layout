"""One copy of a helper at a time, and a record of what went wrong.

Every helper claims a named Windows mutex when it starts. A second copy finds the name taken and leaves; other
programs ask whether a helper is running by asking whether its name is held. The names are in registry.MUTEX.
"""
import ctypes as c
import time
import traceback

ALREADY_EXISTS = 183
SYNCHRONIZE = 0x00100000

_kernel = c.WinDLL('kernel32', use_last_error=True)
_kernel.CreateMutexW.restype = c.c_void_p
_kernel.CreateMutexW.argtypes = [c.c_void_p, c.c_int, c.c_wchar_p]
_kernel.OpenMutexW.restype = c.c_void_p
_kernel.OpenMutexW.argtypes = [c.c_uint32, c.c_int, c.c_wchar_p]
_kernel.CloseHandle.argtypes = [c.c_void_p]


def off_screen():
    """Whether this runs in the background session (0), which has no screen, keys or mouse. NewsMap runs there after a
    restart of the PC and starts the helpers it keeps alive there too."""
    session = c.c_uint32(0xFFFFFFFF)
    return bool(_kernel.ProcessIdToSessionId(_kernel.GetCurrentProcessId(), c.byref(session))) and session.value == 0


def single_instance(name):
    """Claim the name for this program. Returns a handle to keep for as long as the program runs (hand it to
    release() at the end, or just let the program end), or None when another copy already has the name."""
    handle = _kernel.CreateMutexW(None, False, name)
    error = c.get_last_error()
    if not handle:
        raise c.WinError(error)
    if error == ALREADY_EXISTS:
        _kernel.CloseHandle(handle)
        return None
    return handle


def release(handle):
    """Give the name back, so that a copy started right after this one is let in."""
    if handle:
        _kernel.CloseHandle(handle)


def running(name):
    """Whether some program on this PC holds the name."""
    handle = _kernel.OpenMutexW(SYNCHRONIZE, False, name)
    if handle:
        _kernel.CloseHandle(handle)
    return bool(handle)


def record_crash(path, text=None):
    """Write the error being handled (or the text given) to the helper's error file. The helpers run without a
    console, so this file is the only place a failure shows. Plain text; the newest failure replaces the last."""
    try:
        path.write_text(time.strftime('%Y-%m-%d %H:%M:%S\n') + (text or traceback.format_exc()), encoding='utf-8')
    except OSError:
        pass  # nowhere to write it; the helper still must not die of that
