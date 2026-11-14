"""Save and restore the left monitor's visible window bounds. Windows, stdlib only."""
import argparse
import ctypes as c
from ctypes import wintypes as w
import json
import re
from pathlib import Path
import sys
import time
import uuid

if sys.platform != 'win32':
    raise SystemExit('This tool requires Windows.')
u = c.WinDLL('user32', use_last_error=True)
k = c.WinDLL('kernel32', use_last_error=True)
d = c.WinDLL('dwmapi')
g = c.WinDLL('gdi32')
# All coordinates are physical pixels, including on mixed-scale monitors.
u.SetProcessDpiAwarenessContext.argtypes = [c.c_void_p]
u.SetProcessDpiAwarenessContext(c.c_void_p(-4))

class MonitorInfo(c.Structure):
    _fields_ = [('size', w.DWORD), ('rect', w.RECT), ('work', w.RECT),
                ('flags', w.DWORD), ('device', w.WCHAR * 32)]

MONITORPROC = c.WINFUNCTYPE(w.BOOL, w.HMONITOR, w.HDC, c.POINTER(w.RECT), w.LPARAM)
WINDOWPROC = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)

def bind(dll, name, args, result):
    fn = getattr(dll, name)
    fn.argtypes, fn.restype = args, result
    return fn

bind(u, 'EnumDisplayMonitors', [w.HDC, c.c_void_p, MONITORPROC, w.LPARAM], w.BOOL)
bind(u, 'GetMonitorInfoW', [w.HMONITOR, c.POINTER(MonitorInfo)], w.BOOL)
bind(u, 'EnumWindows', [WINDOWPROC, w.LPARAM], w.BOOL)
bind(u, 'IsWindowVisible', [w.HWND], w.BOOL)
bind(u, 'IsIconic', [w.HWND], w.BOOL)
bind(u, 'IsZoomed', [w.HWND], w.BOOL)
bind(u, 'GetWindowTextW', [w.HWND, w.LPWSTR, c.c_int], c.c_int)
bind(u, 'GetClassNameW', [w.HWND, w.LPWSTR, c.c_int], c.c_int)
bind(u, 'GetWindowRect', [w.HWND, c.POINTER(w.RECT)], w.BOOL)
bind(u, 'GetWindowThreadProcessId', [w.HWND, c.POINTER(w.DWORD)], w.DWORD)
bind(u, 'SetWindowPos', [w.HWND, w.HWND, c.c_int, c.c_int, c.c_int, c.c_int, w.UINT], w.BOOL)
bind(u, 'ShowWindowAsync', [w.HWND, c.c_int], w.BOOL)
bind(u, 'GetAsyncKeyState', [c.c_int], c.c_short)
bind(k, 'OpenProcess', [w.DWORD, w.BOOL, w.DWORD], w.HANDLE)
bind(k, 'QueryFullProcessImageNameW', [w.HANDLE, w.DWORD, w.LPWSTR, c.POINTER(w.DWORD)], w.BOOL)
bind(k, 'CloseHandle', [w.HANDLE], w.BOOL)
bind(d, 'DwmGetWindowAttribute', [w.HWND, w.DWORD, c.c_void_p, w.DWORD], c.c_long)
bind(d, 'DwmSetWindowAttribute', [w.HWND, w.DWORD, c.c_void_p, w.DWORD], c.c_long)
bind(g, 'CreateRectRgn', [c.c_int, c.c_int, c.c_int, c.c_int], w.HRGN)
bind(g, 'DeleteObject', [w.HANDLE], w.BOOL)
bind(u, 'SetWindowRgn', [w.HWND, w.HRGN, w.BOOL], c.c_int)
bind(u, 'GetWindowRgnBox', [w.HWND, c.POINTER(w.RECT)], c.c_int)
REGION_CACHE = {}

DEFAULT = Path(__file__).with_name('left-monitor.json')

def rect_list(r):
    return [r.left, r.top, r.right, r.bottom]

def monitors():
    result = []
    @MONITORPROC
    def visit(handle, dc, rect, data):
        info = MonitorInfo()
        info.size = c.sizeof(info)
        if u.GetMonitorInfoW(handle, c.byref(info)):
            result.append(dict(device=info.device, rect=rect_list(info.rect), work=rect_list(info.work)))
        return True
    if not u.EnumDisplayMonitors(None, None, visit, 0):
        raise c.WinError(c.get_last_error())
    return sorted(result, key=lambda m: (m['rect'][0], m['rect'][1]))

def bounds(hwnd, visible=True):
    r = w.RECT()
    if visible and d.DwmGetWindowAttribute(hwnd, 9, c.byref(r), c.sizeof(r)) == 0:
        return rect_list(r)
    if not u.GetWindowRect(hwnd, c.byref(r)):
        raise c.WinError(c.get_last_error())
    return rect_list(r)

def process(hwnd):
    pid = w.DWORD()
    u.GetWindowThreadProcessId(hwnd, c.byref(pid))
    handle = k.OpenProcess(0x1000, False, pid.value)
    if not handle:
        return ''
    try:
        buf, size = c.create_unicode_buffer(32768), w.DWORD(32768)
        return buf.value if k.QueryFullProcessImageNameW(handle, 0, buf, c.byref(size)) else ''
    finally:
        k.CloseHandle(handle)

def windows():
    result = []
    @WINDOWPROC
    def visit(hwnd, data):
        if not u.IsWindowVisible(hwnd):
            return True
        title, cls = c.create_unicode_buffer(2048), c.create_unicode_buffer(256)
        u.GetWindowTextW(hwnd, title, len(title))
        u.GetClassNameW(hwnd, cls, len(cls))
        cloaked = w.DWORD()
        d.DwmGetWindowAttribute(hwnd, 14, c.byref(cloaked), c.sizeof(cloaked))
        if not title.value or cloaked.value or cls.value in ('Progman', 'WorkerW', 'Shell_TrayWnd', 'Shell_SecondaryTrayWnd'):
            return True
        exe = process(hwnd)
        if exe:
            try:
                result.append(dict(hwnd=hwnd, exe=exe, window_class=cls.value,
                                   title=title.value, bounds=bounds(hwnd),
                                   minimized=bool(u.IsIconic(hwnd)), maximized=bool(u.IsZoomed(hwnd))))
            except OSError:
                pass  # The window may have closed during enumeration.
        return True
    if not u.EnumWindows(visit, 0):
        raise c.WinError(c.get_last_error())
    return result

def inside_monitor(window, monitor):
    l, t, r, b = window['bounds']
    ml, mt, mr, mb = monitor['rect']
    return ml <= (l+r)/2 < mr and mt <= (t+b)/2 < mb

def capture(path):
    monitor = monitors()[0]
    selected = [win for win in windows() if not win['minimized'] and inside_monitor(win, monitor)
                and win['title'] != 'Left Monitor Market Ticker']
    if not selected:
        raise ValueError('No visible windows found on the leftmost monitor; existing profile preserved.')
    selected.sort(key=lambda win: (win['bounds'][1], win['bounds'][0]))
    for win in selected:
        win.pop('minimized')
    if path.exists():
        previous = json.loads(path.read_text(encoding='utf-8'))
        for saved in previous.get('windows', []):
            current, _ = match(saved, selected)
            if current:
                for key in ('appearance', 'trim_border', 'hide_taskbar_button'):
                    if key in saved:
                        current[key] = saved[key]
                # The frame trim enlarges the physical window behind its clipped
                # panel. Preserve the intended panel, not that hidden overhang.
                if saved.get('trim_border'):
                    pad = saved['trim_border']
                    l, t, r, b = current['bounds']
                    current['bounds'] = [l+pad, t+pad, r-pad, b-pad]
    profile = dict(version=1, monitor=monitor, windows=selected)
    if path.exists():
        # Windows pinned on other monitors are hand-added; recapture keeps them.
        selected.extend(saved for saved in previous.get('windows', []) if saved.get('monitor'))
        if 'restore_minimized' in previous:
            profile['restore_minimized'] = previous['restore_minimized']
    # Keep the previous snapshot available when recapturing.
    if path.exists():
        path.with_suffix('.json.bak').write_bytes(path.read_bytes())
    temporary = path.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(profile, indent=2, ensure_ascii=False), encoding='utf-8')
    temporary.replace(path)
    print(f'Saved {len(selected)} windows to {path}')
    for win in selected:
        print(f"  {Path(win['exe']).name}: {win['bounds']}")

def target_monitor(profile):
    saved = profile['monitor']
    # DISPLAY numbers are session assignments and can change after power cycling.
    # The saved physical desktop rectangle identifies this panel unambiguously.
    # A taskbar/work-area change must not invalidate otherwise identical geometry.
    found = [m for m in monitors() if m['rect'] == saved['rect']]
    if len(found) != 1:
        raise ValueError('The saved monitor position/resolution is not currently available. Reconnect the portrait monitor and try Restore layout again.')
    return found[0]

def app_identity(executable):
    value = executable.casefold()
    if '\\windowsapps\\' in value:
        value = re.sub(r'_\d+(?:\.\d+){3}_', '_VERSION_', value)
    return value

def match(saved, available):
    candidates = [win for win in available if app_identity(win['exe']) == app_identity(saved['exe'])
                  and win['window_class'] == saved['window_class']
                  and win['title'].endswith(saved.get('title_suffix', ''))]
    # Exact identity first while this session is alive; titles often change with tabs.
    same = [win for win in candidates if win['hwnd'] == saved.get('hwnd')]
    if len(same) == 1:
        return same[0], ''
    same = [win for win in candidates if win['title'] == saved['title']]
    if len(same) == 1:
        return same[0], ''
    if len(candidates) == 1:
        return candidates[0], ''
    meaningful = [win for win in candidates if win['title'].strip().casefold() != Path(win['exe']).stem.casefold()]
    if len(meaningful) == 1:
        return meaningful[0], ''
    return None, 'not open' if not candidates else 'multiple matching windows; recapture to identify the right one'

def close_enough(actual, desired, tolerance=1):
    return all(abs(a-b) <= tolerance for a, b in zip(actual, desired))

def taskbar_buttons(profile, force_show=False):
    """Shell taskbar registration; leaves window styles and Alt+Tab intact."""
    ole = c.WinDLL('ole32')
    bind(ole, 'CoInitializeEx', [c.c_void_p, w.DWORD], c.c_long)
    bind(ole, 'CoCreateInstance', [c.c_void_p, c.c_void_p, w.DWORD, c.c_void_p, c.c_void_p], c.c_long)
    initialized = ole.CoInitializeEx(None, 2)
    pointer = c.c_void_p()
    clsid = (c.c_byte*16).from_buffer_copy(uuid.UUID('56FDF344-FD6D-11D0-958A-006097C9A090').bytes_le)
    iid = (c.c_byte*16).from_buffer_copy(uuid.UUID('56FDF342-FD6D-11D0-958A-006097C9A090').bytes_le)
    try:
        result = ole.CoCreateInstance(c.byref(clsid), None, 1, c.byref(iid), c.byref(pointer))
        if result < 0:
            raise ValueError(f'Could not connect to Windows taskbar: {result:#x}')
        table = c.cast(pointer, c.POINTER(c.POINTER(c.c_void_p))).contents
        result = c.WINFUNCTYPE(c.c_long, c.c_void_p)(table[3])(pointer)
        if result < 0:
            raise ValueError('Windows taskbar initialization failed.')
        available, messages = windows(), []
        for saved in profile['windows']:
            if 'hide_taskbar_button' not in saved:
                continue
            win, reason = match(saved, available)
            if not win:
                continue
            # Pinned windows belong to their own monitor, not the profile's.
            home = dict(rect=saved['monitor']) if saved.get('monitor') else profile['monitor']
            hide = saved['hide_taskbar_button'] and not force_show and (win['minimized'] or inside_monitor(win, home))
            method = 5 if hide else 4
            result = c.WINFUNCTYPE(c.c_long, c.c_void_p, w.HWND)(table[method])(pointer, win['hwnd'])
            if result < 0:
                raise ValueError(f"Taskbar rejected {saved['title']}: {result:#x}")
            border = saved.get('appearance', {}).get('34')
            if border is not None and border != 0xffffffff:
                appearance(win['hwnd'], {'34': border}, force=False)
            messages.append(f"{win['title']}: taskbar button {'hidden' if hide else 'shown'}")
        return messages
    finally:
        if pointer.value:
            c.WINFUNCTYPE(w.ULONG, c.c_void_p)(c.cast(pointer,c.POINTER(c.POINTER(c.c_void_p))).contents[2])(pointer)
        if initialized >= 0:
            ole.CoUninitialize()

def appearance(hwnd, values, force=True):
    # Per-window DWM appearance only: title bars, resize behavior and controls stay.
    for attribute, number in values.items():
        value = w.DWORD(number)
        if not force:
            current = w.DWORD()
            result = d.DwmGetWindowAttribute(hwnd, int(attribute), c.byref(current), c.sizeof(current))
            if result >= 0 and current.value == value.value:
                continue
        result = d.DwmSetWindowAttribute(hwnd, int(attribute), c.byref(value), c.sizeof(value))
        if result < 0:
            raise ValueError(f'Windows rejected appearance attribute {attribute}: {result:#x}')

def clean_borders(profile, path, undo=False):
    target_monitor(profile)
    backup = path.with_name(path.stem + '-borders-backup.json')
    if undo:
        original = json.loads(backup.read_text(encoding='utf-8'))
        # Reverting borders must not revert a newer taskbar-button preference.
        for saved in original['windows']:
            current, _ = match(saved, profile['windows'])
            if current and 'hide_taskbar_button' in current:
                saved['hide_taskbar_button'] = current['hide_taskbar_button']
        for message in restore(original):
            print(message)
        # Remove the temporary restore values from the normal saved layout.
        for saved in original['windows']:
            saved.pop('appearance', None)
            saved.pop('trim_border', None)
        path.write_text(json.dumps(original, indent=2), encoding='utf-8')
        print('Original window borders and layout restored.')
        return
    available = windows()
    before = json.loads(json.dumps(profile))
    for saved, old in zip(profile['windows'], before['windows']):
        if saved.get('monitor'):
            continue  # Pinned on another monitor; position only.
        win, reason = match(saved, available)
        if win is None:
            raise ValueError(f"{saved['title']}: {reason}")
        if not inside_monitor(win, profile['monitor']):
            raise ValueError('A target window moved off the left monitor; no appearance changes applied.')
        values = {}
        for attribute in (33, 34):  # corner preference, border color
            value = w.DWORD()
            result = d.DwmGetWindowAttribute(win['hwnd'], attribute, c.byref(value), c.sizeof(value))
            if result < 0 and attribute == 34:
                # Some Windows builds accept BORDER_COLOR only through the
                # setter; the standard system-controlled color restores it.
                value.value = 0xffffffff
            elif result < 0:
                raise ValueError('This Windows version does not support per-window border appearance.')
            values[str(attribute)] = value.value
        old['appearance'] = values
        saved['appearance'] = {'33': 1, '34': 0xfffffffe}  # square; DWMWA_COLOR_NONE
        if Path(saved['exe']).name.lower() == 'librewolf.exe':
            old['trim_border'] = 0
            saved['trim_border'] = 3
        elif Path(saved['exe']).name.lower() == 'claude.exe':
            # Claude can reset its placement after an expanded/clipped frame.
            # Use a background-colored border without changing its footprint.
            saved['trim_border'] = 0
            saved['appearance']['34'] = 0xfffffffe
        # Fill the tiny horizontal offsets in the previous hand-positioned layout.
        saved['bounds'][0] = profile['monitor']['work'][0]
        saved['bounds'][2] = profile['monitor']['work'][2]
    if not backup.exists():
        backup.write_text(json.dumps(before, indent=2), encoding='utf-8')
    for message in restore(profile):
        print(message)
    path.write_text(json.dumps(profile, indent=2), encoding='utf-8')
    print('Borders removed and corners squared for the saved left-monitor windows; title bars preserved.')

def position(hwnd, desired, tolerance=1):
    # DWM excludes invisible resize borders. Convert desired visible bounds to
    # the outer window rectangle SetWindowPos expects, recalculating after resize.
    for _ in range(3):
        actual, outer = bounds(hwnd), bounds(hwnd, visible=False)
        if close_enough(actual, desired, tolerance):
            return
        l, t, r, b = [desired[i] + outer[i] - actual[i] for i in range(4)]
        if not u.SetWindowPos(hwnd, None, l, t, r-l, b-t, 0x0010 | 0x0004 | 0x0200):
            raise c.WinError(c.get_last_error())
        time.sleep(0.08)
    if not close_enough(bounds(hwnd), desired, tolerance):
        raise ValueError('App refused the saved size (it may enforce a minimum size).')

def position_panel(hwnd, saved):
    desired = saved['bounds']
    trim = saved.get('trim_border', 0)
    # Gecko paints an additional frame even with DWM borders disabled (two
    # physical pixels plus an alignment allowance on this scaled monitor).
    # Enlarge by that amount, then
    # clip exactly at the saved panel edges. This
    # preserves the normal title bar and native resize/window-button behavior.
    l, t, r, b = desired
    # trim_top pushes an app's own title bar above the panel, where the clip hides it.
    position(hwnd, [l-trim, t-trim-saved.get('trim_top', 0), r+trim, b+trim], tolerance=0 if trim else 1)
    if not saved.get('clip', True):
        return  # The app manages its own window region.
    outer = bounds(hwnd, visible=False)
    key = (tuple(outer), tuple(desired))
    if REGION_CACHE.get(hwnd) == key:
        return
    region = g.CreateRectRgn(l-outer[0], t-outer[1], r-outer[0], b-outer[1])
    if not region:
        raise c.WinError(c.get_last_error())
    if not u.SetWindowRgn(hwnd, region, True):
        g.DeleteObject(region)
        raise c.WinError(c.get_last_error())
    REGION_CACHE[hwnd] = key

def restore(profile, dry_run=False, watch=False):
    target_monitor(profile)
    available, used, messages = windows(), set(), []
    present = [m['rect'] for m in monitors()]
    for saved in profile['windows']:
        win, reason = match(saved, available)
        label = Path(saved['exe']).name
        if saved.get('monitor') and saved['monitor'] not in present:
            messages.append(f'{label}: its monitor is not connected')
            continue
        if win is None:
            messages.append(f'{label}: {reason}')
            continue
        if win['hwnd'] in used:
            messages.append(f'{label}: duplicate match; recapture the layout')
            continue
        used.add(win['hwnd'])
        if watch and win['minimized'] and not saved.get('restore_minimized', profile.get('restore_minimized', False)):
            continue  # Keep mode respects deliberate minimization.
        if dry_run:
            messages.append(f"{label}: {win['bounds']} -> {saved['bounds']}")
            continue
        try:
            if win['minimized'] or (win['maximized'] and not saved['maximized']):
                u.ShowWindowAsync(win['hwnd'], 9)  # Restore, without requesting foreground.
                time.sleep(0.15)
            if saved['maximized']:
                if not win['maximized'] or not close_enough(bounds(win['hwnd']), saved['bounds']):
                    if win['maximized']:
                        u.ShowWindowAsync(win['hwnd'], 9)
                        time.sleep(0.15)
                    position(win['hwnd'], saved['bounds'])
                    u.ShowWindowAsync(win['hwnd'], 3)
            else:
                position_panel(win['hwnd'], saved)
            if saved.get('appearance'):
                appearance(win['hwnd'], saved['appearance'], force=not watch)
        except (OSError, ValueError) as exc:
            messages.append(f'{label}: {exc}')
    if not dry_run:
        messages.extend(taskbar_buttons(profile))
    return messages

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['capture', 'restore', 'watch', 'unlock', 'inspect', 'clean-borders', 'restore-borders', 'watch-taskbar', 'show-taskbar-buttons'])
    parser.add_argument('--profile', type=Path, default=DEFAULT)
    parser.add_argument('--dry-run', action='store_true', help='Preview matching and positions without moving windows')
    parser.add_argument('--interval', type=float, default=2, help='Keep-mode interval in seconds (minimum 0.5)')
    args = parser.parse_args()
    lock_stop = args.profile.with_name('layout-lock.stop')
    if args.command == 'unlock':
        lock_stop.touch()
        print('Layout unlocked.')
        return
    if args.command == 'inspect':
        print(json.dumps(dict(monitors=monitors(), windows=windows()), indent=2, ensure_ascii=False))
        return
    if args.command == 'capture':
        capture(args.profile)
        return
    profile = json.loads(args.profile.read_text(encoding='utf-8'))
    if profile.get('version') != 1:
        raise ValueError('Unsupported profile version.')
    if args.command == 'show-taskbar-buttons':
        for saved in profile['windows']:
            if 'hide_taskbar_button' in saved:
                saved['hide_taskbar_button'] = False
        args.profile.write_text(json.dumps(profile, indent=2), encoding='utf-8')
        for message in taskbar_buttons(profile):
            print(message)
        return
    if args.command == 'watch-taskbar':
        bind(k, 'CreateMutexW', [c.c_void_p, w.BOOL, w.LPCWSTR], w.HANDLE)
        mutex = k.CreateMutexW(None, False, 'Local\\PepsiLeftMonitorTaskbarButtons')
        if c.get_last_error() == 183:
            return
        eventproc = c.WINFUNCTYPE(None, w.HANDLE, w.DWORD, w.HWND, w.LONG, w.LONG, w.DWORD, w.DWORD)
        bind(u, 'SetWinEventHook', [w.DWORD, w.DWORD, w.HMODULE, eventproc, w.DWORD, w.DWORD, w.DWORD], w.HANDLE)
        bind(u, 'UnhookWinEvent', [w.HANDLE], w.BOOL)
        bind(u, 'PeekMessageW', [c.POINTER(w.MSG), w.HWND, w.UINT, w.UINT, w.UINT], w.BOOL)
        bind(u, 'TranslateMessage', [c.POINTER(w.MSG)], w.BOOL)
        bind(u, 'DispatchMessageW', [c.POINTER(w.MSG)], c.c_ssize_t)
        current, pending = profile, []
        def repaint_borders():
            available = windows()
            for saved in current['windows']:
                color = saved.get('appearance', {}).get('34')
                win, _ = match(saved, available)
                if win and color is not None:
                    appearance(win['hwnd'], {'34': color})
        @eventproc
        def focus_changed(*unused):
            # Windows and Electron repaint both the activated and deactivated
            # frames. Apply immediately, then after their queued frame updates.
            repaint_borders()
            moment = time.monotonic()
            pending[:] = [moment+.04, moment+.15, moment+.35]
        hook = u.SetWinEventHook(3, 3, None, focus_changed, 0, 0, 0)
        next_scan = 0
        try:
            while True:
                message = w.MSG()
                while u.PeekMessageW(c.byref(message), None, 0, 0, 1):
                    u.TranslateMessage(c.byref(message))
                    u.DispatchMessageW(c.byref(message))
                moment = time.monotonic()
                if pending and moment >= pending[0]:
                    pending.pop(0)
                    repaint_borders()
                if moment >= next_scan:
                    current = json.loads(args.profile.read_text(encoding='utf-8'))
                    taskbar_buttons(current)
                    if not any(saved.get('hide_taskbar_button') for saved in current['windows']):
                        return
                    next_scan = moment+1
                time.sleep(.015)
        finally:
            if hook:
                u.UnhookWinEvent(hook)
            if mutex:
                k.CloseHandle(mutex)
    if args.command in ('clean-borders', 'restore-borders'):
        clean_borders(profile, args.profile, undo=args.command == 'restore-borders')
        return
    if args.command == 'restore' or args.dry_run:
        for msg in restore(profile, dry_run=args.dry_run):
            print(msg)
        print('Preview complete.' if args.dry_run else 'Layout restored for matched windows. See any skips/errors above.')
        return
    bind(k, 'CreateMutexW', [c.c_void_p, w.BOOL, w.LPCWSTR], w.HANDLE)
    lock_mutex = k.CreateMutexW(None, False, 'Local\\PepsiLeftMonitorLayoutLock')
    if c.get_last_error() == 183:
        return
    lock_stop.unlink(missing_ok=True)
    print('Layout locked. Run Unlock layout.cmd to stop.', flush=True)
    previous = None
    while True:
        if lock_stop.exists():
            return
        # Never fight a drag/resize. Wait for the next full interval after release.
        if not any(u.GetAsyncKeyState(key) & 0x8000 for key in (1, 2)):
            profile = json.loads(args.profile.read_text(encoding='utf-8'))
            try:
                messages = restore(profile, watch=True)
            except (OSError, ValueError) as error:
                messages = [str(error)]  # Wait through a disconnected monitor.
            if messages != previous:
                for msg in messages:
                    print(msg, flush=True)
                previous = messages
        time.sleep(max(0.5, args.interval))

if __name__ == '__main__':
    if sys.stdout:
        sys.stdout.reconfigure(errors='replace')
    if sys.stderr:
        sys.stderr.reconfigure(errors='replace')
    try:
        main()
    except KeyboardInterrupt:
        print('\nStopped.')
    except (OSError, ValueError, KeyError) as exc:
        print(f'Error: {exc}', file=sys.stderr)
        sys.exit(1)
