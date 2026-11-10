"""Small scrolling market tape for the left monitor. No account or API key."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from collections import deque
import ctypes as c
from ctypes import wintypes as w
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import subprocess
import sys
import threading
import time
import urllib.request

BASE = Path(__file__).resolve().parent
CONFIG = BASE / 'market-ticker.json'
STOP = BASE / 'market-ticker.stop'
STATE = BASE / 'market-ticker-state.json'

def fetch_quote(symbol, kind):
    if kind == 'crypto':
        url = f'https://api.exchange.coinbase.com/products/{symbol}-USD/stats'
    else:
        url = f'https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?interval=1m&range=1d'
    request = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(request, timeout=10) as response:
        value = json.load(response)
    now = time.time()
    if kind == 'crypto':
        price, previous = float(value['last']), float(value['open'])
        quote_time, session = now, '24H'
    else:
        meta = value['chart']['result'][0]['meta']
        price = float(meta['regularMarketPrice'])
        previous = float(meta.get('previousClose', meta['chartPreviousClose']))
        quote_time = float(meta['regularMarketTime'])
        regular = meta.get('currentTradingPeriod', {}).get('regular', {})
        session = 'SESSION' if regular.get('start', 0) <= now < regular.get('end', 0) else 'CLOSE'
    if not all(math.isfinite(x) and x > 0 for x in (price, previous)):
        raise ValueError('Invalid quote')
    return dict(symbol=symbol, kind=kind, price=price, change=(price/previous-1)*100,
                quote_time=quote_time, fetched=now, session=session)

def taskbars(monitor):
    import screen_layout as layout
    found = []
    @layout.WINDOWPROC
    def visit(hwnd, unused):
        name = c.create_unicode_buffer(256)
        layout.u.GetClassNameW(hwnd, name, 256)
        if name.value in ('Shell_TrayWnd', 'Shell_SecondaryTrayWnd'):
            rect = layout.bounds(hwnd, visible=False)
            if layout.inside_monitor({'bounds': rect}, {'rect': monitor}):
                found.append(hwnd)
        return True
    layout.u.EnumWindows(visit, 0)
    return found

def watchdog(pid, monitor):
    import screen_layout as layout
    layout.bind(layout.k, 'WaitForSingleObject', [w.HANDLE, w.DWORD], w.DWORD)
    handle = layout.k.OpenProcess(0x100000, False, pid)
    if handle:
        layout.k.WaitForSingleObject(handle, 0xffffffff)
        layout.k.CloseHandle(handle)
    for hwnd in taskbars(monitor):
        layout.u.ShowWindowAsync(hwnd, 8)

class Ticker:
    def __init__(self):
        import screen_layout as layout
        import tkinter as tk
        import tkinter.font as fonts
        self.layout, self.tk = layout, tk
        self.config = json.loads(CONFIG.read_text())
        self.monitor = layout.monitors()[0]
        self.rect = self.monitor['rect']
        self.height = self.rect[3] - self.monitor['work'][3]
        if self.height < 32 or self.height > 140:
            self.height = 72
        self.lock, self.quotes, self.errors = threading.Lock(), {}, {}
        self.shutdown = threading.Event()
        self.root = tk.Tk()
        self.root.title('Left Monitor Market Ticker')
        self.root.overrideredirect(True)
        self.root.attributes('-topmost', True)
        self.width = self.rect[2] - self.rect[0]
        self.root.geometry(f'{self.width}x{self.height}+0+0')
        self.root.configure(bg='#1b1a18')
        self.canvas = tk.Canvas(self.root, bg='#1b1a18', highlightthickness=0)
        self.canvas.pack(fill='both', expand=True)
        self.price_font = fonts.Font(family='Consolas', size=-24, weight='bold')
        self.symbol_font = fonts.Font(family='Segoe UI', size=-21, weight='bold')
        self.small_font = fonts.Font(family='Segoe UI', size=-12)
        self.change_font = fonts.Font(family='Consolas', size=-16)
        self.history = {}
        self.make_artwork()
        self.position, self.last_tick, self.paused = 0., time.perf_counter(), False
        self.hovered = False
        self.menu = tk.Menu(self.root, tearoff=False)
        self.menu.add_command(label='Pause / resume scrolling', command=self.pause)
        self.menu.add_command(label='Refresh prices now', command=self.refresh)
        self.menu.add_separator()
        self.menu.add_command(label='Close ticker and restore taskbar', command=self.close)
        self.canvas.bind('<Button-3>', lambda e: self.menu.tk_popup(e.x_root, e.y_root))
        self.canvas.bind('<Enter>', lambda e: setattr(self, 'hovered', True))
        self.canvas.bind('<Leave>', lambda e: setattr(self, 'hovered', False))
        self.root.bind('<Escape>', lambda e: self.close())
        self.root.protocol('WM_DELETE_WINDOW', self.close)
        self.root.update_idletasks()
        layout.bind(layout.u, 'GetParent', [w.HWND], w.HWND)
        self.hwnd = layout.u.GetParent(self.root.winfo_id())
        if not self.hwnd:
            self.hwnd = self.root.winfo_id()
        # Position in physical pixels after Tk creates its native wrapper.
        layout.u.SetWindowPos(self.hwnd, w.HWND(-1), self.rect[0], self.rect[3]-self.height,
                              self.width, self.height, 0x0010)
        self.original_taskbars = taskbars(self.rect)
        subprocess.Popen([sys.executable, str(Path(__file__)), '--watch-parent', str(__import__('os').getpid()),
                          '--monitor='+','.join(map(str, self.rect))], creationflags=0x08000000)
        self.hide_taskbar()
        threading.Thread(target=self.poll, daemon=True).start()
        self.root.after(0, self.draw)
        self.root.after(1000, self.housekeeping)

    def pause(self):
        self.paused = not self.paused

    def refresh(self):
        self.next_crypto = self.next_stocks = 0

    def hide_taskbar(self):
        for hwnd in taskbars(self.rect):
            self.layout.u.ShowWindowAsync(hwnd, 0)

    def poll(self):
        self.next_crypto = self.next_stocks = 0
        with ThreadPoolExecutor(max_workers=4) as pool:
            while not self.shutdown.is_set():
                now, work = time.time(), []
                if now >= self.next_crypto:
                    work += [(s, 'crypto') for s in self.config['crypto']]
                    self.next_crypto = now + self.config.get('crypto_refresh_seconds', 5)
                if now >= self.next_stocks:
                    work += [(s, 'stock') for s in self.config['stocks']]
                    self.next_stocks = now + self.config.get('stock_refresh_seconds', 30)
                futures = {(s, k): pool.submit(fetch_quote, s, k) for s, k in work}
                for (symbol, kind), future in futures.items():
                    try:
                        quote = future.result()
                        with self.lock:
                            self.quotes[symbol] = quote
                            self.history.setdefault(symbol, deque(maxlen=24)).append(quote['price'])
                            self.errors.pop(symbol, None)
                    except Exception as error:
                        with self.lock:
                            self.errors[symbol] = str(error)
                if work:
                    with self.lock:
                        state = dict(updated=time.time(), quotes=dict(self.quotes), errors=dict(self.errors))
                    temp = STATE.with_suffix('.tmp')
                    temp.write_text(json.dumps(state, indent=2))
                    temp.replace(STATE)
                self.shutdown.wait(1)

    def make_artwork(self):
        from PIL import Image, ImageTk
        background = Image.new('RGB', (self.width, self.height))
        colors = []
        for y in range(self.height):
            mix = y/max(self.height-1, 1)
            colors.append(tuple(round(a+(b-a)*mix) for a,b in zip((27,26,24),(27,26,24))))
        for y,color in enumerate(colors):
            for x in range(self.width):background.putpixel((x,y),color)
        self.background = ImageTk.PhotoImage(background)
        edges = []
        for flip in (False, True):
            edge = Image.new('RGBA', (28,self.height))
            for x in range(28):
                alpha = round(245*((x if flip else 27-x)/27)**1.3)
                for y,color in enumerate(colors):edge.putpixel((x,y),(*color,alpha))
            edges.append(ImageTk.PhotoImage(edge))
        self.edge_left,self.edge_right = edges

    def draw(self):
        now = time.perf_counter()
        if not self.paused and not self.hovered:
            self.position += min(now-self.last_tick,.1)*self.config.get('scroll_pixels_per_second',70)
        self.last_tick = now
        self.canvas.delete('all')
        self.canvas.create_image(0,0,image=self.background,anchor='nw')
        with self.lock:
            quotes,errors = dict(self.quotes),dict(self.errors)
            history = {s:list(values) for s,values in self.history.items()}
        cells = []
        for symbol in self.config['crypto']+self.config['stocks']:
            quote = quotes.get(symbol)
            price = f"${quote['price']:,.2f}" if quote else ('unavailable' if symbol in errors else 'loading…')
            width = max(255, 171+self.price_font.measure(price))
            cells.append((symbol,quote,price,width))
        total = sum(cell[3] for cell in cells)
        self.position %= max(total,1)
        for repeat in range(math.ceil(self.width/max(total,1))+1):
            x = -self.position+repeat*total
            for symbol,quote,price,width in cells:
                if x+width>0 and x<self.width:
                    center = self.height/2
                    name_x = x+26
                    self.canvas.create_text(name_x,center-12,text=symbol,fill='#ece8e1',font=self.symbol_font,anchor='w')
                    stale = quote and time.time()-quote['fetched']>(30 if quote['kind']=='crypto' else 120)
                    context = '24H' if quote and quote['kind']=='crypto' else ('CLOSE' if quote and quote['session']=='CLOSE' else 'SESSION')
                    self.canvas.create_text(name_x+1,center+15,text=context,fill='#8a847a',font=self.small_font,anchor='w')
                    price_x = x+96
                    self.canvas.create_text(price_x,center-12,text=price,fill='#ece8e1',font=self.price_font,anchor='w')
                    if quote:
                        positive = quote['change']>=0
                        color = '#d9a657' if stale else ('#7fbf8f' if positive else '#e06c6c')
                        arrow = '▲' if positive else '▼'
                        change = 'STALE' if stale else f"{arrow} {abs(quote['change']):.2f}%"
                        self.canvas.create_text(price_x,center+15,text=change,fill=color,font=self.change_font,anchor='w')
                        samples = history.get(symbol,[])
                        sx,sy = x+width-69,center+2
                        if len(samples)>=2:
                            lo,hi = min(samples),max(samples)
                            span = hi-lo
                            points = []
                            for i,value in enumerate(samples):
                                points.extend((sx+i*47/(len(samples)-1),sy+14-(value-lo)*23/span if span else sy+3))
                            self.canvas.create_line(*points,fill=color if span else '#8a847a',width=1.5)
                            ex,ey=points[-2:]
                            self.canvas.create_oval(ex-2,ey-2,ex+2,ey+2,fill=color,outline='')
                    self.canvas.create_line(x+width-1,17,x+width-1,self.height-17,fill='#3a3834')
                x += width
        self.canvas.create_image(0,0,image=self.edge_left,anchor='nw')
        self.canvas.create_image(self.width-28,0,image=self.edge_right,anchor='nw')
        self.canvas.create_line(0,0,self.width,0,fill='#3a3834')
        self.root.after(20,self.draw)

    def housekeeping(self):
        if STOP.exists():
            self.close()
            return
        self.hide_taskbar()
        self.root.after(1500, self.housekeeping)

    def close(self):
        self.shutdown.set()
        for hwnd in taskbars(self.rect):
            self.layout.u.ShowWindowAsync(hwnd, 8)
        self.root.destroy()

    def run(self):
        try:
            self.root.mainloop()
        finally:
            for hwnd in taskbars(self.rect):
                self.layout.u.ShowWindowAsync(hwnd, 8)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--stop', action='store_true')
    parser.add_argument('--check-feeds', action='store_true')
    parser.add_argument('--watch-parent', type=int)
    parser.add_argument('--monitor')
    args = parser.parse_args()
    if args.check_feeds:
        config = json.loads(CONFIG.read_text())
        for kind in ('crypto', 'stocks'):
            for symbol in config[kind]:
                print(json.dumps(fetch_quote(symbol, 'stock' if kind=='stocks' else kind)))
        return
    if args.stop:
        STOP.touch()
        return
    if args.watch_parent:
        watchdog(args.watch_parent, list(map(int, args.monitor.split(','))))
        return
    import screen_layout as layout
    layout.bind(layout.k, 'CreateMutexW', [c.c_void_p, w.BOOL, w.LPCWSTR], w.HANDLE)
    mutex = layout.k.CreateMutexW(None, False, 'Local\\PepsiLeftMonitorMarketTape')
    if c.get_last_error() == 183:
        return
    if STOP.exists():
        STOP.unlink()
    try:
        Ticker().run()
    finally:
        if mutex:
            layout.k.CloseHandle(mutex)

if __name__ == '__main__':
    main()
