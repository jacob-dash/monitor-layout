"""Live hardware stats drawn inside the main monitor's taskbar, left of its tray icons and clock.

The strip is click-through: the mouse reaches the taskbar underneath as if the strip were not there.
"""
import argparse
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import shutil
import subprocess
import threading
import time

BASE = Path(__file__).resolve().parent
STOP = BASE / 'taskbar-stats.stop'
LOG = BASE / 'taskbar-stats-error.log'
TRACE = BASE / 'taskbar-stats.log'  # one line each time the strip's visibility changes
TEXT, MUTED, TRACK, ACCENT, WARN, BAD = '#f3f3f3', '#9d9d9d', '#3d3d3d', '#d97757', '#d9a657', '#e06c6c'
GPU_QUERY = ['nvidia-smi', '--query-gpu=utilization.gpu,temperature.gpu,memory.used,memory.total',
             '--format=csv,noheader,nounits']
TRAY_INSET, GAP = 215, 26  # logical pixels: room kept for the tray icons and clock; space between stats
GIB = 1024**3

def level(percent):
    return BAD if percent >= 90 else WARN if percent >= 70 else ACCENT

def rate(bytes_per_second):
    if bytes_per_second >= 1024**2:
        return f'{bytes_per_second/1024**2:.1f} MB/s'
    return f'{bytes_per_second/1024:.0f} KB/s'

def uptime(seconds):
    days, rest = divmod(int(seconds), 86400)
    return (f'{days}d ' if days else '') + f'{rest//3600}h {rest % 3600//60}m'

class Stats:
    def __init__(self):
        import psutil
        import screen_layout as layout
        import tkinter as tk
        import tkinter.font as fonts
        self.layout, self.psutil, u = layout, psutil, layout.u
        layout.bind(u, 'GetParent', [w.HWND], w.HWND)
        layout.bind(u, 'IsWindow', [w.HWND], w.BOOL)
        layout.bind(u, 'GetWindowLongPtrW', [w.HWND, c.c_int], c.c_ssize_t)
        layout.bind(u, 'SetWindowLongPtrW', [w.HWND, c.c_int, c.c_ssize_t], c.c_ssize_t)
        layout.bind(u, 'GetDC', [w.HWND], w.HDC)
        layout.bind(u, 'ReleaseDC', [w.HWND, w.HDC], c.c_int)
        layout.bind(layout.g, 'GetPixel', [w.HDC, c.c_int, c.c_int], w.DWORD)
        layout.bind(u, 'WindowFromPoint', [w.POINT], w.HWND)
        layout.bind(u, 'GetAncestor', [w.HWND, w.UINT], w.HWND)
        layout.bind(u, 'ShowWindow', [w.HWND, c.c_int], w.BOOL)
        layout.bind(u, 'GetForegroundWindow', [], w.HWND)
        layout.bind(u, 'GetWindow', [w.HWND, w.UINT], w.HWND)
        layout.bind(u, 'MonitorFromWindow', [w.HWND, w.DWORD], w.HMONITOR)
        self.seen = None
        self.taskbar = self.find_taskbar()
        self.gpu, self.shutdown, self.stopped, self.placed = None, threading.Event(), False, None
        self.network, self.network_time = psutil.net_io_counters(), time.monotonic()
        self.disks, self.disk_refresh, self.ticks = [], 0, 0
        self.root = tk.Tk()
        self.root.title('Taskbar Stats')
        self.root.overrideredirect(True)
        self.root.report_callback_exception = self.failed
        self.canvas = tk.Canvas(self.root, bg='#202020', highlightthickness=0)
        self.canvas.pack(fill='both', expand=True)
        self.fonts = fonts
        self.root.update_idletasks()
        self.hwnd = u.GetParent(self.root.winfo_id()) or self.root.winfo_id()
        # Never takes focus, and lets every click, hover and right-click through to the
        # taskbar beneath (layered + transparent). Owned by the taskbar, so it always sits
        # directly on top of it and drops behind fullscreen apps together with it.
        u.SetWindowLongPtrW(self.hwnd, -20, u.GetWindowLongPtrW(self.hwnd, -20) | 0x08000000 | 0x00000080 | 0x00080000 | 0x00000020)
        layout.bind(u, 'SetLayeredWindowAttributes', [w.HWND, w.DWORD, c.c_ubyte, w.DWORD], w.BOOL)
        u.SetLayeredWindowAttributes(self.hwnd, 0, 255, 2)  # fully opaque to the eye
        u.SetWindowLongPtrW(self.hwnd, -8, self.taskbar)
        psutil.cpu_percent()
        threading.Thread(target=self.poll_gpu, daemon=True).start()
        self.root.after(100, self.tick)

    def find_taskbar(self):
        layout, found = self.layout, []
        # The main monitor is the one whose origin is the desktop origin.
        monitor = next(m for m in layout.monitors() if m['rect'][:2] == [0, 0])
        @layout.WINDOWPROC
        def visit(hwnd, unused):
            name = c.create_unicode_buffer(64)
            layout.u.GetClassNameW(hwnd, name, 64)
            if name.value in ('Shell_TrayWnd', 'Shell_SecondaryTrayWnd') and layout.u.IsWindowVisible(hwnd) \
                    and layout.inside_monitor({'bounds': layout.bounds(hwnd, visible=False)}, monitor):
                found.append(hwnd)
            return True
        layout.u.EnumWindows(visit, 0)
        if not found:
            raise ValueError('No taskbar found on the main monitor.')
        return found[0]

    def failed(self, kind, error, trace):
        # pythonw has no console; record the failure and keep ticking.
        import traceback
        LOG.write_text(''.join(traceback.format_exception(kind, error, trace)))
        self.root.after(5000, self.tick)

    def poll_gpu(self):
        while not self.shutdown.is_set():
            try:
                line = subprocess.run(GPU_QUERY, capture_output=True, text=True, timeout=5,
                                      creationflags=0x08000000).stdout.splitlines()[0]
                self.gpu = [float(value) for value in line.split(',')]
            except (OSError, ValueError, IndexError, subprocess.SubprocessError):
                self.gpu = None
            self.shutdown.wait(2)

    def modules(self):
        """(label, value, widest expected value, meter percent or None) per stat."""
        psutil = self.psutil
        now, counters = time.monotonic(), psutil.net_io_counters()
        elapsed = max(now-self.network_time, .001)
        down = (counters.bytes_recv-self.network.bytes_recv)/elapsed
        up = (counters.bytes_sent-self.network.bytes_sent)/elapsed
        self.network, self.network_time = counters, now
        if now >= self.disk_refresh:
            self.disks, self.disk_refresh = [], now+30
            for part in psutil.disk_partitions():
                if 'fixed' in part.opts:
                    try:
                        # shutil, because older psutil's disk_usage fails on new Pythons.
                        self.disks.append((part.device.rstrip('\\'), shutil.disk_usage(part.mountpoint)))
                    except OSError:
                        pass
        cpu, memory = psutil.cpu_percent(), psutil.virtual_memory()
        result = [('CPU', f'{cpu:.0f}%', '100%', cpu)]
        if self.gpu:
            load, heat, used, total = self.gpu
            result += [('GPU', f'{load:.0f}%  {heat:.0f}°C', '100%  88°C', load),
                       ('VRAM', f'{used/1024:.1f} / {total/1024:.0f} GB', '88.8 / 88 GB', used/total*100)]
        result.append(('RAM', f'{memory.used/GIB:.1f} / {memory.total/GIB:.0f} GB', '888.8 / 888 GB', memory.percent))
        for device, usage in self.disks:
            result.append((device, f'{usage.free/GIB:.0f} GB free', '8888 GB free', usage.used/usage.total*100))
        result += [('DOWN', rate(down), '888.8 MB/s', None), ('UP', rate(up), '888.8 MB/s', None),
                   ('UPTIME', uptime(time.time()-psutil.boot_time()), '88d 23h 59m', None)]
        return result

    def trace(self, text):
        try:
            if TRACE.exists() and TRACE.stat().st_size > 200_000:
                TRACE.write_text('')
            with TRACE.open('a', encoding='utf-8') as file:
                file.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")
        except OSError:
            pass

    def keep_fullscreen_on_top(self):
        """A focused fullscreen window (a borderless game such as WoW) on the taskbar's monitor stays above the
        taskbar. Windows sometimes leaves the taskbar on top after focus visits another window and comes back;
        this puts the game back on top of its band, without moving focus."""
        u = self.layout.u
        game = u.GetForegroundWindow()
        if not game or game in (self.taskbar, self.hwnd):
            return
        name = c.create_unicode_buffer(64)
        u.GetClassNameW(game, name, 64)
        if name.value in ('Progman', 'WorkerW', 'Shell_TrayWnd', 'Shell_SecondaryTrayWnd'):
            return
        info, rect = self.layout.MonitorInfo(), w.RECT()
        info.size = c.sizeof(info)
        if not u.GetMonitorInfoW(u.MonitorFromWindow(self.taskbar, 2), c.byref(info)) or not u.GetWindowRect(game, c.byref(rect)):
            return
        screen = info.rect
        if rect.left > screen.left or rect.top > screen.top or rect.right < screen.right or rect.bottom < screen.bottom:
            return  # not covering the whole monitor
        h = u.GetWindow(game, 3)  # walk up from the game: is the taskbar or the strip above it?
        while h:
            if h in (self.taskbar, self.hwnd):
                u.SetWindowPos(game, w.HWND(0), 0, 0, 0, 0, 0x0013)  # HWND_TOP; no move, size or activation
                self.trace('fullscreen window was under the taskbar; raised it back on top')
                return
            h = u.GetWindow(h, 3)

    def follow_taskbar(self):
        """Sit directly above the taskbar in the window stack and nowhere higher, so whatever covers the taskbar
        (a fullscreen video or game, a flyout, a menu) covers the strip too. Hidden while the taskbar is."""
        u, d = self.layout.u, self.layout.d
        topmost = lambda hwnd: bool(u.GetWindowLongPtrW(hwnd, -20) & 0x00000008)
        self.keep_fullscreen_on_top()
        cloaked = w.DWORD()
        d.DwmGetWindowAttribute(self.taskbar, 14, c.byref(cloaked), c.sizeof(cloaked))
        bar_shown, bar_top = bool(u.IsWindowVisible(self.taskbar)) and not cloaked.value, topmost(self.taskbar)
        above = u.GetWindow(self.taskbar, 3)  # GW_HWNDPREV: the window directly above the taskbar
        seen = (bar_shown, bar_top, above == self.hwnd)
        if seen != self.seen:
            title = c.create_unicode_buffer(80)
            u.GetWindowTextW(u.GetForegroundWindow(), title, 80)
            self.trace(f'taskbar shown={bar_shown} topmost={bar_top}; strip directly above it={above == self.hwnd}; focused window: {title.value!r}')
            self.seen = seen
        if not bar_shown:
            if u.IsWindowVisible(self.hwnd):
                u.ShowWindow(self.hwnd, 0)
            return
        if not u.IsWindowVisible(self.hwnd):
            u.ShowWindow(self.hwnd, 4)  # show without taking focus
        if above == self.hwnd and topmost(self.hwnd) == bar_top:
            return
        if topmost(self.hwnd) and not bar_top:
            u.SetWindowPos(self.hwnd, w.HWND(-2), 0, 0, 0, 0, 0x0013)  # the taskbar dropped back: so does the strip
            above = u.GetWindow(self.taskbar, 3)
            if above == self.hwnd:
                return
        # Going in behind the window above the taskbar puts the strip between the two. When that window is in
        # the other band (topmost or not), the top of the taskbar's own band is the same place.
        if above and topmost(above) == bar_top:
            after = above
        else:
            after = -1 if bar_top else 0
        u.SetWindowPos(self.hwnd, w.HWND(after), 0, 0, 0, 0, 0x0013)

    def tick(self):
        u = self.layout.u
        if STOP.exists() or not u.IsWindow(self.taskbar):
            self.stopped = STOP.exists()  # A vanished taskbar means Explorer restarted; main() reattaches.
            self.root.destroy()
            return
        left, top, right, bottom = self.layout.bounds(self.taskbar, visible=False)
        scale = (bottom-top)/48
        modules = self.modules()
        if self.placed is None or self.placed[0] != scale:
            self.label_font = self.fonts.Font(family='Segoe UI', size=-round(10*scale))
            self.value_font = self.fonts.Font(family='Segoe UI Semibold', size=-round(13*scale))
        gap = round(GAP*scale)
        widths = [max(self.value_font.measure(widest), self.label_font.measure(label)) for label, _, widest, _ in modules]
        width, height = sum(widths)+gap*len(widths), bottom-top-3
        target = (scale, right-round(TRAY_INSET*scale)-width, top+2, width, height)
        if target != self.placed or self.layout.bounds(self.hwnd, visible=False) != [target[1], target[2], target[1]+width, target[2]+height]:
            self.root.geometry(f'{width}x{height}+0+0')
            u.SetWindowPos(self.hwnd, None, target[1], target[2], width, height, 0x0010 | 0x0004)  # size only; follow_taskbar sets the stacking
            self.placed = target
        self.follow_taskbar()
        if self.ticks % 10 == 9:
            try:
                moved = self.find_taskbar() != self.taskbar
            except ValueError:
                moved = False  # No taskbar there right now (display asleep); wait for it.
            if moved:
                self.trace('the main monitor has a new taskbar; reattaching')
                self.root.destroy()  # main() builds a fresh strip on the new taskbar
                return
        if self.ticks % 5 == 0:
            # Match the taskbar's own shade, read from the strip just left of the stats.
            dc = u.GetDC(None)
            color = self.layout.g.GetPixel(dc, target[1]-4, top+(bottom-top)//2)
            u.ReleaseDC(None, dc)
            if color != 0xffffffff:
                self.canvas.configure(bg=f'#{color & 255:02x}{color >> 8 & 255:02x}{color >> 16 & 255:02x}')
        self.ticks += 1
        canvas, x = self.canvas, gap//2
        canvas.delete('all')
        for (label, value, _, meter), size in zip(modules, widths):
            canvas.create_text(x, height*.27, text=label, fill=MUTED, font=self.label_font, anchor='w')
            canvas.create_text(x, height*.60, text=value, fill=TEXT, font=self.value_font, anchor='w')
            if meter is not None:
                y, thick = round(height*.87), max(2, round(1.5*scale))
                canvas.create_rectangle(x, y, x+size, y+thick, fill=TRACK, outline='')
                canvas.create_rectangle(x, y, x+size*min(meter, 100)/100, y+thick, fill=level(meter), outline='')
            x += size+gap
        self.root.after(1000, self.tick)

    def run(self):
        try:
            self.root.mainloop()
        finally:
            self.shutdown.set()
        return self.stopped

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stop', action='store_true')
    args = parser.parse_args()
    if args.stop:
        STOP.touch()
        return
    import screen_layout as layout
    layout.bind(layout.k, 'CreateMutexW', [c.c_void_p, w.BOOL, w.LPCWSTR], w.HANDLE)
    mutex = layout.k.CreateMutexW(None, False, 'Local\\PepsiTaskbarStats')
    if c.get_last_error() == 183:
        return
    STOP.unlink(missing_ok=True)
    try:
        while not STOP.exists():
            try:
                if Stats().run():
                    break
            except Exception:
                import traceback
                LOG.write_text(traceback.format_exc())
            time.sleep(3)  # Taskbar missing or Explorer restarting; try again.
    finally:
        if mutex:
            layout.k.CloseHandle(mutex)

if __name__ == '__main__':
    main()
