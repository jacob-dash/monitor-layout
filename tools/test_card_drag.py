"""Drag the Market Wall's cards with the mouse in a wall of its own, and check what comes of it.

    python tools/test_card_drag.py [picture.png]

Everything is a second copy: the server on a spare port with made-up prices, a settings file in a temporary folder,
a window parked off the screen with its own browser profile. No feed is opened, Nova's page is not loaded, and the
running wall is not touched. The mouse events are the browser's own trusted ones (DevTools' Input domain), so the
PC's pointer does not move. With a picture path, the window is photographed in the middle of a drag.
Needs pywebview. Not part of check.py: it opens a window."""
import base64
import copy
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import market_wall as wall  # noqa: E402
from deskkit import wallwindow  # noqa: E402

PORT = 18792
FRESH = copy.deepcopy(wall.state)
LEFT, RIGHT = 1, 2
failed = []


def check(what, ok, detail=''):
    print(f'{"ok    " if ok else "FAILED"} {what}' + (f'   {detail}' if detail and not ok else ''), flush=True)
    if not ok:
        failed.append(what)


def series(symbol, span, wait=False):
    start = 100.0 + sum(map(ord, symbol)) % 90
    candles = [[start+n % 7, start+n % 7+2, start+n % 7-2, start+n % 5, 1798000000+n*600, 10+n] for n in range(39)]
    return dict(symbol=symbol, name=symbol, currency='USD', price=candles[-1][3], start=start, day_start=start, change=1.0, range=span,
                candles=candles, open=True, late=False)


class Handler(wall.Handler):
    port, slow, broken = PORT, 0, False

    def reply(self, status, body, kind='application/json'):
        if kind.startswith('text/javascript'):
            body = body.replace(b"'http://127.0.0.1:8777'", b"'http://127.0.0.1:9'")   # never a second page of Nova's
        super().reply(status, body, kind)

    def do_POST(self):
        if self.path == '/api/action' and Handler.broken:
            return self.reply(500, dict(error='Broken for the test.'))
        if self.path == '/api/action':
            time.sleep(Handler.slow)
        super().do_POST()


class Mouse:
    def __init__(self, window):
        self.window, self.held, self.at = window, 0, (0, 0)

    def tell(self, method, **values):
        """One DevTools order; returns its answer."""
        from System import Func, Type
        started = []
        self.window.native.Invoke(Func[Type](lambda: started.append(
            self.window.native.browser.webview.CoreWebView2.CallDevToolsProtocolMethodAsync(method, json.dumps(values)))))
        if not started[0].Wait(5000):
            raise TimeoutError(method)
        return json.loads(started[0].Result)

    def send(self, kind, button='none', **more):
        self.tell('Input.dispatchMouseEvent', type=kind, x=self.at[0], y=self.at[1], button=button, buttons=self.held, pointerType='mouse', **more)

    def move(self, x, y, steps=6):
        (a, b) = self.at
        for n in range(1, steps+1):
            self.at = (a+(x-a)*n/steps, b+(y-b)*n/steps)
            self.send('mouseMoved', 'left' if self.held & LEFT else 'none')

    def press(self, button='left'):
        self.held |= LEFT if button == 'left' else RIGHT
        self.send('mousePressed', button, clickCount=1)

    def release(self, button='left'):
        self.held &= ~(LEFT if button == 'left' else RIGHT)
        self.send('mouseReleased', button, clickCount=1)

    def key(self, name, code):
        for kind in ('rawKeyDown', 'keyUp'):
            self.tell('Input.dispatchKeyEvent', type=kind, key=name, code=name, windowsVirtualKeyCode=code)


def cases(window, picture):
    def ask(script):
        begun = time.monotonic()
        answer = wallwindow.run_script(window, script)
        if answer is None and time.monotonic()-begun > 1.9:
            print(f'       (no answer from the page in 2 s: {script[:60]})', flush=True)
        return answer
    mouse = Mouse(window)
    order = lambda: ask('[...grid.children].map(e => e.dataset.symbol)')
    saved = lambda: [entry['symbol'] for entry in json.loads(wall.STATE.read_text(encoding='utf-8'))['symbols']]

    def until(what, seconds=6):
        end = time.monotonic()+seconds
        while time.monotonic() < end:
            if what():
                return True
            time.sleep(0.05)
        return False

    def middle(symbol):
        return ask(f'(() => {{ const b = element({json.dumps(symbol)}).getBoundingClientRect(); return [b.left+b.width/2, b.top+b.height/2]; }})()')

    def hold(symbol, onto=None):
        mouse.move(*middle(symbol))
        mouse.press()
        if onto:
            mouse.move(*middle(onto))
    marks = lambda: ask("[document.querySelector('.held')?.dataset.symbol ?? null, document.querySelector('.landing')?.dataset.symbol ?? null]")
    still = lambda: ask("!drag && !document.querySelector('.held, .landing, .dragging') && [...grid.children].every(e => !e.style.transform)")

    check('the page shows its cards', until(lambda: order() == list('ABCDEFGHI')), order())
    wall.save()

    hold('A', 'E')
    check('in a drag the card in hand and the one it lands on are marked', (seen := marks()) == ['A', 'E'], seen)
    a, e = middle('A'), middle('E')
    check('the card follows the mouse', abs(a[0]-e[0]) < 2 and abs(a[1]-e[1]) < 2, (a, e))
    if picture:
        mouse.move(e[0]+60, e[1]+50)
        Path(picture).write_bytes(base64.b64decode(mouse.tell('Page.captureScreenshot')['data']))
    price = lambda symbol: ask(f"element('{symbol}').querySelector('.price').textContent")
    wall.tick('A', 123.45, time.time()), wall.tick('C', 234.56, time.time())
    check('prices go on during a drag, on the card in hand too', until(lambda: (price('A'), price('C')) == ('123.45', '234.56'), 3), (price('A'), price('C')))
    ask('poll(true)')
    time.sleep(0.5)
    check('a redraw in the middle leaves the drag as it was', (seen := marks()) == ['A', 'E'], seen)
    mouse.release()
    check('the two swap places', until(lambda: order() == list('EBCDAFGHI')) and until(still), (order(), saved()))
    check('the new order is saved', saved() == list('EBCDAFGHI'), saved())

    now = list('EBCDAFGHI')
    version = wall.state['version']
    nothing = lambda what: (time.sleep(0.4), check(what, order() == now and wall.state['version'] == version and still(), (order(), wall.state['version'], version, ask('JSON.stringify(drag)'))))
    x, y = middle('B')
    mouse.move(x, y), mouse.press(), mouse.release()
    nothing('a click changes nothing')
    mouse.press(), mouse.move(x+4, y+4, 4)
    check('a small movement starts no drag', (seen := marks()) == [None, None], seen)
    mouse.release()
    nothing('nor does letting go after it')
    hold('B', 'F')
    mouse.key('Escape', 27)
    check('Escape puts the card back at once', still())
    mouse.release()
    nothing('and letting go afterwards changes nothing')
    for where, spot in (('the movers', '[innerWidth-40, innerHeight/2]'), ('the strip', '[300, 12]'), ('outside the window', '[innerWidth/2, innerHeight+200]')):
        hold('B', 'F'), mouse.move(*ask(spot))
        check(f'over {where} no card is marked as the landing', (seen := marks()) == ['B', None], seen)
        mouse.release()
        nothing(f'letting go over {where} changes nothing')
    hold('B', 'F'), mouse.move(*middle('C')), mouse.move(x, y), mouse.release()
    nothing('back on its own place: nothing')
    hold('B', 'F'), mouse.press('right'), mouse.release('right')
    check('the right button in a drag opens no search', ask('picker.hidden'))
    mouse.key('Escape', 27), mouse.release()
    nothing('and that drag can still be called off')
    hold('B', 'F')
    wall.act(dict(do='view', view='status'))
    check('another view over the charts ends the drag', until(still, 3))
    mouse.release()
    wall.act(dict(do='view', view='wall'))
    time.sleep(0.5)
    version = wall.state['version']
    nothing('and nothing was swapped')

    hold('B', 'F')
    wall.act(dict(do='remove', symbol='F'))
    check('the landing card removed meanwhile: the drag ends', until(lambda: 'F' not in order() and still()), (order(), marks()))
    mouse.key('Escape', 27), mouse.release()
    wall.act(dict(do='add', symbol='F', name='F'))
    until(lambda: 'F' in order())
    hold('B', 'D')
    wall.act(dict(do='remove', symbol='B'))
    check('the card in hand removed meanwhile: the drag ends', until(lambda: 'B' not in order() and still()), order())
    mouse.release()
    until(lambda: order() == saved())
    now = list('ECDAGHIF')
    version = wall.state['version']
    nothing('no other card was touched')

    Handler.broken = True
    hold('E', 'G'), mouse.release()
    check('a swap the server refuses is said and taken back', until(still) and order() == now and ask("!swapNote.hidden && swapNote.textContent") == 'Broken for the test.', order())
    Handler.broken = False
    Handler.slow = 0.6
    hold('E', 'G'), mouse.release()
    time.sleep(0.2)
    check('with a slow answer the card waits where it was let go', (seen := marks()) == ['E', 'G'], seen)
    check('and is swapped when it comes', until(lambda: order() == list('GCDAEHIF') and still()), order())
    Handler.slow = 0
    for n in range(12):   # many quick ones: page and server must end up agreeing
        one, other = order()[n % 8], order()[(n*3+1) % 8]
        if one != other:
            hold(one, other), mouse.release()
    check('after many quick swaps page and file agree, no card lost', until(lambda: order() == saved() and still()) and sorted(order()) == list('ACDEFGHI'), (order(), saved()))

    mouse.move(*middle('A'))
    check('the read-out under the mouse works as before', ask("!!element('A').querySelector('.chart.hover')"))
    mouse.press('right'), mouse.release('right')
    check('a right-click opens the search as before', until(lambda: ask('!picker.hidden && picking.old') == 'A', 2))
    mouse.key('Escape', 27)
    mouse.tell('Input.dispatchMouseEvent', type='mouseWheel', x=mouse.at[0], y=mouse.at[1], deltaX=0, deltaY=100)
    check('the wheel peeks at another range as before', until(lambda: ask("tiles.get('A').range") == '5D', 3))

    last = order()
    wall.state.clear(), wall.state.update(copy.deepcopy(FRESH))
    wall.load()
    wallwindow.reload(window)
    time.sleep(1)
    check('a restart from the saved file shows the same order', until(lambda: order() == last), (order(), last))


def main():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        wall.STATE, wall.series, wall.extras = Path(folder) / 'state.json', series, lambda: dict(strip=[], breadth=None, sectors=[], movers={}, stale=[])
        wall.state.update(symbols=[dict(symbol=symbol, name=symbol) for symbol in 'ABCDEFGHI'], view='wall', board=1)
        server = ThreadingHTTPServer(('127.0.0.1', PORT), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        import webview
        window = webview.create_window('Card drag test', f'http://localhost:{PORT}/wall', frameless=True, easy_drag=False, focus=False, x=-20000, y=-20000,
                                       width=1280, height=720, background_color='#1b1a18')

        def run():
            try:
                for _ in range(100):
                    if wallwindow.run_script(window, 'document.readyState') == 'complete':
                        break
                    time.sleep(0.1)
                cases(window, sys.argv[1] if len(sys.argv) > 1 else None)
            except Exception as error:
                check('the test itself', False, repr(error))
            finally:
                window.destroy()
        webview.start(run, private_mode=False, storage_path=str(Path(folder) / 'browser'))
        server.shutdown()
    print('All good.' if not failed else f'{len(failed)} failed.')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
