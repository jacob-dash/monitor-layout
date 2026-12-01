"""Hardware figures for the desktop strips: CPU, GPU (nvidia-smi), VRAM, RAM, fixed disks, network and uptime.

HardwareStats().modules() returns one (label, value, widest expected value, meter percent or None) per
figure; the widest value lets a strip give each figure a steady width. The GPU is read on a
background thread every two seconds; everything else is read when modules() is called.
"""
import shutil
import subprocess
import threading
import time

GIB = 1024**3
GPU_QUERY = ['nvidia-smi', '--query-gpu=utilization.gpu,temperature.gpu,memory.used,memory.total',
             '--format=csv,noheader,nounits']


def rate(bytes_per_second):
    if bytes_per_second >= 1024**2:
        return f'{bytes_per_second/1024**2:.1f} MB/s'
    return f'{bytes_per_second/1024:.0f} KB/s'


def uptime(seconds):
    days, rest = divmod(int(seconds), 86400)
    return (f'{days}d ' if days else '') + f'{rest//3600}h {rest % 3600//60}m'


def parse_gpu(line):
    """nvidia-smi's CSV line as [load, temperature, used MiB, total MiB]; a field it can't report
    (some cards answer '[Invalid Argument]' for the temperature) becomes None."""
    values = []
    for field in line.split(','):
        try:
            values.append(float(field))
        except ValueError:
            values.append(None)
    if len(values) != 4 or values[0] is None:
        raise ValueError(line)
    return values


class HardwareStats:
    def __init__(self):
        import psutil
        self.psutil = psutil
        self.gpu, self.shutdown = None, threading.Event()
        self.network, self.network_time = psutil.net_io_counters(), time.monotonic()
        self.disks, self.disk_refresh = [], 0
        psutil.cpu_percent()
        threading.Thread(target=self.poll_gpu, daemon=True).start()

    def close(self):
        self.shutdown.set()

    def poll_gpu(self):
        while not self.shutdown.is_set():
            try:
                line = subprocess.run(GPU_QUERY, capture_output=True, text=True, timeout=5,
                                      creationflags=0x08000000).stdout.splitlines()[0]
                self.gpu = parse_gpu(line)
            except (OSError, ValueError, IndexError, subprocess.SubprocessError):
                self.gpu = None
            self.shutdown.wait(2)

    def modules(self):
        psutil = self.psutil
        now, counters = time.monotonic(), psutil.net_io_counters()
        elapsed = max(now - self.network_time, .001)
        down = (counters.bytes_recv - self.network.bytes_recv) / elapsed
        up = (counters.bytes_sent - self.network.bytes_sent) / elapsed
        self.network, self.network_time = counters, now
        if now >= self.disk_refresh:
            self.disks, self.disk_refresh = [], now + 30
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
            result.append(('GPU', f'{load:.0f}%' + (f'  {heat:.0f}°C' if heat is not None else ''),
                           '100%  88°C' if heat is not None else '100%', load))
            if used is not None and total:
                result.append(('VRAM', f'{used/1024:.1f}/{total/1024:.0f} GB', '88.8/88 GB', used / total * 100))
        result.append(('RAM', f'{memory.used/GIB:.1f}/{memory.total/GIB:.0f} GB', '888.8/88 GB', memory.percent))
        for device, usage in self.disks:
            result.append((f'{device} FREE', f'{usage.free/GIB:.0f} GB', '8888 GB', usage.used / usage.total * 100))
        result += [('DOWN', rate(down), '88.8 MB/s', None), ('UP', rate(up), '88.8 MB/s', None),
                   ('UPTIME', uptime(time.time() - psutil.boot_time()), '88d 23h 59m', None)]
        return result
