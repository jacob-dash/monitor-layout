"""Bring another program's window to the front, start the program when it has no window to bring, or lay its
window over a part of the screen without its title bar and border (and give it back as it was).

Only the window is touched: it is found by the program file it belongs to, moved, sized and put in front.
Nothing inside it is read, typed into or clicked.
"""
import ctypes as c
import ctypes.wintypes
import os
from pathlib import Path
import subprocess
import uuid

# Own copies of the libraries, so the argument types set here do not change anyone else's.
_user = c.WinDLL('user32', use_last_error=True)
_kernel = c.WinDLL('kernel32', use_last_error=True)
_each = c.WINFUNCTYPE(c.c_bool, c.c_void_p, c.c_void_p)
_user.EnumWindows.argtypes = [_each, c.c_void_p]
_user.GetForegroundWindow.restype = _user.GetWindow.restype = c.c_void_p
_user.GetWindow.argtypes = [c.c_void_p, c.c_uint]
_user.GetWindowLongPtrW.restype = c.c_ssize_t
_user.GetWindowLongPtrW.argtypes = [c.c_void_p, c.c_int]
_user.GetWindowThreadProcessId.restype = c.wintypes.DWORD
_user.GetWindowThreadProcessId.argtypes = [c.c_void_p, c.POINTER(c.wintypes.DWORD)]
_user.ShowWindow.argtypes = [c.c_void_p, c.c_int]
_user.PostMessageW.argtypes = [c.c_void_p, c.c_uint, c.c_void_p, c.c_void_p]
_user.AttachThreadInput.argtypes = [c.wintypes.DWORD, c.wintypes.DWORD, c.c_bool]
for _name in ('IsWindowVisible', 'IsIconic', 'GetWindowTextLengthW', 'SetForegroundWindow', 'BringWindowToTop'):
    getattr(_user, _name).argtypes = [c.c_void_p]
_kernel.OpenProcess.restype = c.c_void_p
_kernel.OpenProcess.argtypes = [c.wintypes.DWORD, c.c_bool, c.wintypes.DWORD]
_kernel.QueryFullProcessImageNameW.argtypes = [c.c_void_p, c.wintypes.DWORD, c.c_wchar_p, c.POINTER(c.wintypes.DWORD)]
_kernel.CloseHandle.argtypes = [c.c_void_p]
_kernel.GetCurrentThreadId.restype = c.wintypes.DWORD


class _Placement(c.Structure):
    _fields_ = [('length', c.c_uint), ('flags', c.c_uint), ('show', c.c_uint), ('min', c.wintypes.POINT), ('max', c.wintypes.POINT),
                ('normal', c.wintypes.RECT)]


_user.FindWindowW.restype = c.c_void_p
_user.FindWindowW.argtypes = [c.c_wchar_p, c.c_wchar_p]
_user.IsZoomed.argtypes = [c.c_void_p]
_user.GetWindowRect.argtypes = [c.c_void_p, c.POINTER(c.wintypes.RECT)]
_user.SetWindowPos.argtypes = [c.c_void_p, c.c_void_p, c.c_int, c.c_int, c.c_int, c.c_int, c.c_uint]
_gdi = c.WinDLL('gdi32', use_last_error=True)
_gdi.CreateRectRgn.restype = c.c_void_p
_gdi.CreateRectRgn.argtypes = [c.c_int]*4
_gdi.GetRgnBox.argtypes = [c.c_void_p, c.POINTER(c.wintypes.RECT)]
_gdi.DeleteObject.argtypes = [c.c_void_p]
_user.GetWindowRgn.argtypes = [c.c_void_p, c.c_void_p]
_user.SetWindowRgn.argtypes = [c.c_void_p, c.c_void_p, c.c_bool]
_user.SetWindowLongPtrW.restype = c.c_ssize_t
_user.SetWindowLongPtrW.argtypes = [c.c_void_p, c.c_int, c.c_ssize_t]
_user.GetWindowPlacement.argtypes = _user.SetWindowPlacement.argtypes = [c.c_void_p, c.POINTER(_Placement)]
_dwm = c.WinDLL('dwmapi')
_dwm.DwmSetWindowAttribute.argtypes = [c.c_void_p, c.c_uint, c.c_void_p, c.c_uint]
NOSIZE, NOMOVE, NOZORDER, NOACTIVATE, SHOW = 0x0001, 0x0002, 0x0004, 0x0010, 0x0040
FRAME = 0x00C40000  # window style: the title bar and the sizing border
_laid = {}  # window -> what lay_over last did to it, so that a window already in place is left alone


def belongs(path, program):
    """Whether a running program file is the one meant: the same file name, somewhere in the same folder. (An
    app that updates itself keeps each version in a folder of its own beside its starter: exodus\\Exodus.exe
    starts exodus\\app-26.10.21\\Exodus.exe.)"""
    path, folder = os.path.normcase(str(path)), os.path.normcase(str(Path(program).parent))
    return os.path.basename(path) == os.path.normcase(Path(program).name) and path.startswith(folder + os.sep)


def program_of(window):
    """The program file a window belongs to, or None when Windows will not say."""
    pid = c.wintypes.DWORD()
    _user.GetWindowThreadProcessId(window, c.byref(pid))
    process = _kernel.OpenProcess(0x1000, False, pid.value)  # query limited information: the file name, no more
    if not process:
        return None
    try:
        text, size = c.create_unicode_buffer(1024), c.wintypes.DWORD(1024)
        return text.value if _kernel.QueryFullProcessImageNameW(process, 0, text, c.byref(size)) else None
    finally:
        _kernel.CloseHandle(process)


def windows_of(program):
    """The program's main windows, front-most first: shown or minimised, titled, with no owner, and not a tool
    window. Its hidden helper windows are left out."""
    found = []

    def look(window, unused):
        if (_user.IsWindowVisible(window) and not _user.GetWindow(window, 4) and _user.GetWindowTextLengthW(window)
                and not _user.GetWindowLongPtrW(window, -20) & 0x80 and belongs(program_of(window) or '', program)):
            found.append(window)
        return True
    _user.EnumWindows(_each(look), None)
    return found


def bring_forward(window):
    """Restore the window if it is minimised and put it in front. True when it ended up in front; otherwise
    Windows has only made its taskbar button flash."""
    if _user.IsIconic(window):
        _user.ShowWindow(window, 9)  # restore
    _user.SetForegroundWindow(window)
    if _user.GetForegroundWindow() != window:
        # Windows lets only the program in front hand the front to another. Sharing that program's input for
        # a moment makes this one count as it.
        ours, theirs = _kernel.GetCurrentThreadId(), _user.GetWindowThreadProcessId(_user.GetForegroundWindow(), None)
        if theirs and theirs != ours and _user.AttachThreadInput(ours, theirs, True):
            try:
                _user.BringWindowToTop(window)
                _user.SetForegroundWindow(window)
            finally:
                _user.AttachThreadInput(ours, theirs, False)
    return _user.GetForegroundWindow() == window


def show_or_start(program):
    """Bring the program's window to the front ("shown"), or start the program when it has none ("started").
    Starting one that is running without a window is left to the program itself: one that allows a single copy
    shows the copy that is running. FileNotFoundError when there is no window and no such file."""
    program = Path(program)
    found = windows_of(program)
    if found:
        bring_forward(found[0])
        return 'shown'
    if not program.is_file():
        raise FileNotFoundError(f'{program.stem} is not installed where it was looked for ({program}).')
    # Started on its own, not as part of the helper: none of the helper's browser settings, and no console.
    settings = {key: value for key, value in os.environ.items() if not key.startswith('WEBVIEW2_')}
    subprocess.Popen([str(program)], cwd=program.parent, env=settings, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
    return 'started'


_user.FindWindowExW.restype = c.c_void_p
_user.FindWindowExW.argtypes = [c.c_void_p, c.c_void_p, c.c_wchar_p, c.c_wchar_p]
_user.GetClassNameW.argtypes = [c.c_void_p, c.c_wchar_p, c.c_int]


def titled(title):
    """The window with exactly this title, or None. Explorer makes stand-in windows of its own that carry
    another window's title (class Windows.Internal.Shell.TabProxyWindow, a small box at the screen's top-left
    corner), and Windows can name one of those first; they are passed over, and a visible window is
    preferred to a hidden one."""
    found, after, name = None, None, c.create_unicode_buffer(256)
    while True:
        after = _user.FindWindowExW(None, after, None, title)
        if not after:
            return found
        _user.GetClassNameW(after, name, 256)
        if name.value.startswith('Windows.Internal.Shell.'):
            continue
        if _user.IsWindowVisible(after):
            return after
        found = found or after


def outline(window):
    """Where a window is on the screen as (left, top, width, height), or None."""
    box = c.wintypes.RECT()
    if not (window and _user.GetWindowRect(window, c.byref(box))):
        return None
    return box.left, box.top, box.right-box.left, box.bottom-box.top


def placement(window):
    """Where the window sits when it is not minimised and whether it is minimised or maximised, to hand back
    to let_go() later."""
    kept = _Placement(length=c.sizeof(_Placement))
    return kept if _user.GetWindowPlacement(window, c.byref(kept)) else None


def lay_over(window, box):
    """Restore and position before exposing the window, avoiding animation across monitors."""
    restoring = _user.IsIconic(window) or _user.IsZoomed(window)
    if restoring:
        # Cloaking preserves discovery while suppressing the old on-screen position during restoration.
        _dwm.DwmSetWindowAttribute(window, 13, c.byref(c.c_int(1)), 4)
        _dwm.DwmSetWindowAttribute(window, 3, c.byref(c.c_int(1)), 4)
    try:
        return _lay_over(window, box)
    finally:
        if restoring:
            _dwm.DwmSetWindowAttribute(window, 13, c.byref(c.c_int(0)), 4)
            _dwm.DwmSetWindowAttribute(window, 3, c.byref(c.c_int(0)), 4)


def _lay_over(window, box):
    """Lay the window exactly over box (left, top, width, height on the screen), above other windows and
    without its title bar and sizing border; let_go() puts both back. (Leaving them undrawn with a window
    region would change less, but Windows 11 goes on drawing the title bar of a window like Exodus's over
    whatever is above it.) Call it again and again: a window already in place is left alone. One that will not
    be made as small as the box (it has a smallest size of its own) keeps its own size from the box's top left
    corner, and what runs past the box on the right or at the bottom is cut off: not drawn and not clickable,
    so nothing beside the box is covered. Returns True once the window is in place."""
    if _user.IsIconic(window) or _user.IsZoomed(window):
        _user.ShowWindow(window, 4)  # as an ordinary window, without taking the keyboard
    style, changed = _user.GetWindowLongPtrW(window, -16), 0
    if style & FRAME:
        _user.SetWindowLongPtrW(window, -16, style & ~FRAME)
        changed = 0x0020  # the frame changed: have the window work its inside out again
    done = _laid.get(window) or {}
    tries = done.get('tries', 0) if done.get('box') == box else 0
    if changed or (outline(window) != box and tries < 6):
        _laid[window] = dict(box=box, tries=tries+1)
        _user.SetWindowPos(window, c.c_void_p(-1), *box, NOACTIVATE | SHOW | changed)
    if not _user.GetWindowLongPtrW(window, -20) & 0x8:
        # In place but not above the others: it would sit behind the wall. OBS got into a state where Windows
        # says yes to "topmost" and does nothing until the window has been told "not topmost" first (2026-12-23).
        for order in (-2, -1):
            _user.SetWindowPos(window, c.c_void_p(order), 0, 0, 0, 0, NOSIZE | NOMOVE | NOACTIVATE)
    now = outline(window)
    if not now:
        return False
    # Cut to the box. Looked at every time: the program may put a region of its own back.
    cut = (0, 0, min(now[2], box[2]), min(now[3], box[3])) if now[2] > box[2] or now[3] > box[3] else None
    if _region(window) != cut:
        _user.SetWindowRgn(window, _gdi.CreateRectRgn(*cut) if cut else None, True)  # the region is Windows' to free from here on
    return now[:2] == box[:2]


def _region(window):
    """The rectangle a window is cut to, in its own coordinates, or None when it is whole."""
    region, box = _gdi.CreateRectRgn(0, 0, 0, 0), c.wintypes.RECT()
    try:
        if _user.GetWindowRgn(window, region) in (0, 1):  # no region, or an empty one
            return None
        _gdi.GetRgnBox(region, c.byref(box))
        return box.left, box.top, box.right, box.bottom
    finally:
        _gdi.DeleteObject(region)


def step_aside(window):
    """Off the screen for now, as it is; lay_over() brings it back."""
    now = outline(window)
    if now and now[:2] == (-32000, -32000):
        return
    _laid.pop(window, None)
    _user.SetWindowPos(window, None, -32000, -32000, 0, 0, NOSIZE | NOZORDER | NOACTIVATE)


def out_of_sight(window):
    """Whether a window is minimised, parked off the screen (step_aside), or gone."""
    now = outline(window)
    return bool(_user.IsIconic(window)) or not now or now[0] <= -30000


def close(window, was=None):
    """Ask a window to close, as its own close button does (the program may still ask something first). One
    that lay_over() placed is hidden and given back its place and frame first (was, from placement()), so the
    program remembers where it was on the screen rather than off it."""
    if was:
        _user.ShowWindow(window, 0)
        let_go(window, was, minimise=False, shown=False)
    _user.PostMessageW(window, 0x0010, 0, 0)  # WM_CLOSE


def let_go(window, was=None, minimise=True, shown=True):
    """Undo lay_over(): the window is whole and has its title bar and sizing border again, no longer stays above the
    others, and goes back to where placement() found it (given as `was`), minimised unless told otherwise."""
    _laid.pop(window, None)
    _user.SetWindowRgn(window, None, True)
    _user.SetWindowLongPtrW(window, -16, _user.GetWindowLongPtrW(window, -16) | FRAME)
    _user.SetWindowPos(window, c.c_void_p(-2), 0, 0, 0, 0, NOSIZE | NOMOVE | NOACTIVATE | 0x0020)
    if was:
        back = _Placement.from_buffer_copy(was)
        maximised = back.show == 3
        if minimise:
            back.show, back.flags = 7, 2 if maximised else 0  # minimised without taking the keyboard; back to maximised if it was
        elif back.show == 2:
            back.show = 4
        if not shown:
            back.show = 0  # left hidden
        _user.SetWindowPlacement(window, c.byref(back))


def taskbar_button(window, show):
    """Take a window's button off the taskbar, or put it back. This is the taskbar's own list (ITaskbarList):
    the window's styles and its place in Alt+Tab are left alone. Windows may put a button back by itself when
    the window is shown again, so a button that must stay away is taken off again now and then. Returns
    whether the taskbar took the request."""
    ole = c.WinDLL('ole32')
    ole.CoCreateInstance.argtypes = [c.c_void_p, c.c_void_p, c.wintypes.DWORD, c.c_void_p, c.c_void_p]
    began = ole.CoInitializeEx(None, 2)
    taskbar = c.c_void_p()
    kind = (c.c_byte*16).from_buffer_copy(uuid.UUID('56FDF344-FD6D-11D0-958A-006097C9A090').bytes_le)
    face = (c.c_byte*16).from_buffer_copy(uuid.UUID('56FDF342-FD6D-11D0-958A-006097C9A090').bytes_le)
    try:
        if ole.CoCreateInstance(c.byref(kind), None, 1, c.byref(face), c.byref(taskbar)) < 0:
            return False
        calls = c.cast(taskbar, c.POINTER(c.POINTER(c.c_void_p))).contents  # 2 release, 3 start, 4 add a button, 5 take one off
        try:
            return (c.WINFUNCTYPE(c.c_long, c.c_void_p)(calls[3])(taskbar) >= 0
                    and c.WINFUNCTYPE(c.c_long, c.c_void_p, c.c_void_p)(calls[4 if show else 5])(taskbar, window) >= 0)
        finally:
            c.WINFUNCTYPE(c.c_ulong, c.c_void_p)(calls[2])(taskbar)
    finally:
        if began >= 0:
            ole.CoUninitialize()
