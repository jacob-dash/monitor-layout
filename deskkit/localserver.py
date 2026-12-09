"""The local web server a wall serves its pages from: this PC only, and only to its own pages.

A helper subclasses LocalHandler, sets `port` and `pages`, and writes do_GET and do_POST with the three helpers
below. The server itself is the standard ThreadingHTTPServer on 127.0.0.1.
"""
from http.server import BaseHTTPRequestHandler
import json
import re

KINDS = {'css': 'text/css', 'js': 'text/javascript'}


def origins(port):
    """The two addresses a page of this server can have."""
    return {f'http://localhost:{port}', f'http://127.0.0.1:{port}'}


class LocalHandler(BaseHTTPRequestHandler):
    port = 0        # set by the helper
    pages = None    # the folder its pages are in (a pathlib.Path)

    def log_message(self, *unused):
        pass  # no console to write to

    def reply(self, status, body, kind='application/json'):
        """Send bytes as they are, anything else as JSON. Never cached: the pages are read from disk each time."""
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

    def trusted(self):
        """Local pages only: refuse other sites' scripts (a foreign Origin) and rebound host names (a foreign Host)."""
        allowed = origins(self.port)
        origin = self.headers.get('Origin')
        return 'http://'+self.headers.get('Host', '') in allowed and (origin is None or origin in allowed)

    def serve_page(self, path):
        """Answer a request for one of the helper's own files: "/" is control.html, "/wall" is wall.html, and
        "/name.css" or "/name.js" is that file from the pages folder. Returns False when the path is none of these."""
        if path in ('/', '/wall'):
            self.reply(200, (self.pages / ('wall.html' if path == '/wall' else 'control.html')).read_bytes(), 'text/html; charset=utf-8')
            return True
        asset = re.fullmatch(r'/([\w-]+\.(css|js))', path)
        if asset and (self.pages / asset.group(1)).is_file():
            self.reply(200, (self.pages / asset.group(1)).read_bytes(), KINDS[asset.group(2)]+'; charset=utf-8')
            return True
        return False

    def body(self, limit=65536):
        """The JSON a page posted, read up to the limit."""
        length = int(self.headers.get('Content-Length', 0))
        if length > limit:
            self.close_connection = True  # the rest stays unread, so a kept-alive connection could not be reused
        return json.loads(self.rfile.read(min(length, limit)))
