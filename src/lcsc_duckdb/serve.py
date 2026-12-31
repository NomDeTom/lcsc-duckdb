"""Serves the built web app to this computer only.

Python's own file server lacks range requests, which DuckDB-Wasm needs to read parts of the Parquet files.
"""

from __future__ import annotations

import os
import re
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class Handler(SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    # Set here because Windows' registry can give .js the wrong type.
    extensions_map = {"": "application/octet-stream", ".html": "text/html; charset=utf-8",
                      ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml",
                      ".json": "application/json", ".wasm": "application/wasm", ".woff2": "font/woff2",
                      ".woff": "font/woff"}

    def local(self) -> bool:
        """Only this computer's own address: stops other web pages reaching in through a DNS trick."""
        port = self.server.server_port
        hosts = [f"127.0.0.1:{port}", f"localhost:{port}"]
        if port == 80:  # browsers leave it out
            hosts += ["127.0.0.1", "localhost"]
        return self.headers.get("Host") in hosts

    def send_head(self):
        if not self.local():
            return self.send_error(403)
        if self.path.split("?")[0] in ("/", "/search", "/app"):
            self.path = "/index.html"
        path = self.translate_path(self.path)
        try:
            f = open(path, "rb")
        except OSError:
            return self.send_error(404)
        size = os.fstat(f.fileno()).st_size
        start, end = 0, size - 1
        m = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
        if m and any(m.groups()):
            a, b = m.groups()
            start = int(a) if a else max(0, size - int(b))
            end = min(int(b), size - 1) if a and b else size - 1
            if start > end:
                f.close()
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return None
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        self.left = end - start + 1
        f.seek(start)
        self.send_header("Content-Type", self.guess_type(path))
        self.send_header("Content-Length", str(self.left))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        return f

    def do_POST(self):
        """The search page reports its use to /api/events. Here that is accepted and thrown away."""
        self.close_connection = True
        if not self.local():
            return self.send_error(403)
        self.send_response(204 if self.path == "/api/events" else 404)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def copyfile(self, src, dst):
        while self.left > 0 and (chunk := src.read(min(self.left, 1 << 20))):
            dst.write(chunk)
            self.left -= len(chunk)

    def log_message(self, *a):
        pass


class Server(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"  # on Windows, two copies could share the port

    def __init__(self, dist: Path, port: int):
        super().__init__(("127.0.0.1", port), partial(Handler, directory=str(dist)))

    def handle_error(self, request, client):
        if not isinstance(sys.exc_info()[1], ConnectionError):  # the page dropping a request is normal
            super().handle_error(request, client)
