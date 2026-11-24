"""Look at a wall page without touching the wall that is running: opens the page in a window parked off the
screen, photographs the window itself and closes it. The Market Wall's /wall?preview loads no Nova page,
follows and sets no view and reports no tile positions, so a change to wall.html, wall.css or wall.js can be
checked while the real wall is in use (the running server reads those files from disk at every load).

    python tools/preview_wall.py out.png [seconds to wait] [address]

Needs pywebview and Pillow."""
import ctypes as c
import ctypes.wintypes
from pathlib import Path
import sys
import time

out = sys.argv[1]
wait = float(sys.argv[2]) if len(sys.argv) > 2 else 9
url = sys.argv[3] if len(sys.argv) > 3 else 'http://localhost:8792/wall?preview'
import webview
window = webview.create_window('Wall preview', url, frameless=True, x=-20000, y=-20000, width=1280, height=720, background_color='#1b1a18')


def shoot():
    time.sleep(wait)
    from PIL import Image
    user, gdi = c.windll.user32, c.windll.gdi32
    user.GetDC.restype = gdi.CreateCompatibleDC.restype = gdi.CreateCompatibleBitmap.restype = c.c_void_p
    gdi.SelectObject.argtypes = [c.c_void_p, c.c_void_p]
    gdi.CreateCompatibleDC.argtypes = [c.c_void_p]
    gdi.CreateCompatibleBitmap.argtypes = [c.c_void_p, c.c_int, c.c_int]
    user.PrintWindow.argtypes = [c.c_void_p, c.c_void_p, c.c_uint]
    gdi.GetDIBits.argtypes = [c.c_void_p, c.c_void_p, c.c_uint, c.c_uint, c.c_void_p, c.c_void_p, c.c_uint]
    hwnd = window.native.Handle.ToInt64()
    # the same correction the walls make: the page must be as large as its window before it is photographed
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from deskkit import wallwindow
    if wallwindow.fill(window):
        time.sleep(2)
    box = c.wintypes.RECT()
    user.GetWindowRect(c.c_void_p(hwnd), c.byref(box))
    w, h = box.right-box.left, box.bottom-box.top
    screen = user.GetDC(None)
    memory = gdi.CreateCompatibleDC(screen)
    bitmap = gdi.CreateCompatibleBitmap(screen, w, h)
    gdi.SelectObject(memory, bitmap)
    user.PrintWindow(hwnd, memory, 2)  # 2: render the full content, which a browser window needs

    class Header(c.Structure):
        _fields_ = [('size', c.c_uint32), ('w', c.c_int32), ('h', c.c_int32), ('planes', c.c_uint16), ('bits', c.c_uint16),
                    ('compression', c.c_uint32), ('image', c.c_uint32), ('x', c.c_int32), ('y', c.c_int32), ('used', c.c_uint32), ('important', c.c_uint32)]
    header = Header(c.sizeof(Header), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    pixels = c.create_string_buffer(w*h*4)
    gdi.GetDIBits(memory, bitmap, 0, h, pixels, c.byref(header), 0)
    Image.frombuffer('RGBA', (w, h), pixels, 'raw', 'BGRA', 0, 1).convert('RGB').save(out)
    print('saved', out, w, h)
    window.destroy()


webview.start(shoot)
