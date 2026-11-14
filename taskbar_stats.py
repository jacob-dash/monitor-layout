"""Live hardware stats drawn inside the right monitor's taskbar, beside its clock."""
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
TEXT, MUTED, TRACK, ACCENT, WARN, BAD = '#f3f3f3', '#9d9d9d', '#3d3d3d', '#d97757', '#d9a657', '#e06c6c'
GPU_QUERY = ['nvidia-smi', '--query-gpu=utilization.gpu,temperature.gpu,memory.used,memory.total',
             '--format=csv,noheader,nounits']
CLOCK_INSET, GAP = 150, 26  # logical pixels: room kept for the taskbar clock; space between stats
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
        self.canvas.bind('<Double-Button-1>', lambda e: subprocess.Popen('taskmgr', shell=True))
        self.fonts = fonts
        self.root.update_idletasks()
        self.hwnd = u.GetParent(self.root.winfo_id()) or self.root.winfo_id()
        # Never takes focus. Owned by the taskbar, so it always sits directly
        # on top of it and drops behind fullscreen apps together with it.
        u.SetWindowLongPtrW(self.hwnd, -20, u.GetWindowLongPtrW(self.hwnd, -20) | 0x08000000 | 0x00000080)
        u.SetWindowLongPtrW(self.hwnd, -8, self.taskbar)
        psutil.cpu_percent()
        threading.Thread(target=self.poll_gpu, daemon=True).start()
        self.root.after(100, self.tick)

    def find_taskbar(self):
        layout, found = self.layout, []
        monitor = layout.monitors()[-1]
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
            raise ValueError('No taskbar found on the right monitor.')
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
        target = (scale, right-round(CLOCK_INSET*scale)-width, top+2, width, height)
        if target != self.placed or self.layout.bounds(self.hwnd, visible=False) != [target[1], target[2], target[1]+width, target[2]+height]:
            self.root.geometry(f'{width}x{height}+0+0')
            u.SetWindowPos(self.hwnd, w.HWND(-1), target[1], target[2], width, height, 0x0010)
            self.placed = target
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
