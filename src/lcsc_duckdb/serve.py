"""Serves the built web app to this computer only, with the part search that `presets.html` uses.

Python's own file server lacks range requests, which DuckDB-Wasm needs to read parts of the Parquet files.
"""

from __future__ import annotations

import json
import os
import re
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import duckdb

from .search import CatalogDB, parse_cli_filter
from .units import slugify_attr


def by_code(db: CatalogDB, codes: list[str]) -> dict:
    """Stock and price for the parts on the BOM, including any that have sold out."""
    conn = db._connect()
    try:
        rows = conn.execute("SELECT lcsc, package, library_type, stock, coalesce(price_10, price_1) AS price, datasheet "
                            "FROM components WHERE list_contains(?, lcsc)", [codes])
        names = [d[0] for d in rows.description]
        return {"parts": [dict(zip(names, r)) for r in rows.fetchall()]}
    finally:
        conn.close()


def search(db: CatalogDB, qs: str) -> dict:
    """Parts for presets.html: the same search and filter text as `lcsc-db search`, one page of results as JSON."""
    p = {k: v[0] for k, v in parse_qs(qs).items()}
    if "codes" in p:
        return by_code(db, p["codes"].split(","))
    filters = [parse_cli_filter(f) for f in parse_qs(qs).get("f", [])]
    found = db.search(query=p.get("q"), category=p.get("cat"), subcategory=p.get("sub"), package=p.get("pkg"),
                      library_type=p.get("lib"), sort_by=p.get("sort", "stock_desc"), price_qty=10, filters=filters,
                      limit=max(0, min(int(p.get("limit", 5)), 100)))
    packages = []
    if p.get("pkg"):  # the search page matches whole package names, so its link needs them all
        conn = db._connect()
        try:
            packages = [r[0] for r in conn.execute(
                "SELECT DISTINCT package FROM components WHERE stock > 0 AND category = ? AND subcategory = coalesce(?, subcategory)"
                " AND package ILIKE ? ORDER BY 1", [p.get("cat"), p.get("sub"), f"%{p['pkg']}%"]).fetchall()]
        finally:
            conn.close()
    keep = ("lcsc", "mfr_part", "manufacturer", "package", "library_type", "stock", "price_10", "price_1", "datasheet")
    return {"total": found["total_matches"], "packages": packages, "parts": [
        {**{k: x[k] for k in keep},
         "specs": {slugify_attr(k): v for k, v in x["attrs"].items()}} for x in found["parts"]]}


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
        if self.path.split("?")[0] == "/api/search":
            return self.send_search()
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

    def send_search(self):
        try:
            code, body = 200, search(self.server.db, urlsplit(self.path).query)
        except ValueError as e:  # a filter value it can't read
            code, body = 400, {"error": str(e)}
        except (duckdb.Error, OSError) as e:  # usually the database being rebuilt
            code, body = 503, {"error": f"The parts database can't be read right now. {e}"}
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def copyfile(self, src, dst):
        while self.left > 0 and (chunk := src.read(min(self.left, 1 << 20))):
            dst.write(chunk)
            self.left -= len(chunk)

    def log_message(self, *a):
        pass


class Server(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"  # on Windows, two copies could share the port

    def __init__(self, dist: Path, db_path: Path, port: int):
        self.db = CatalogDB(db_path)
        super().__init__(("127.0.0.1", port), partial(Handler, directory=str(dist)))

    def handle_error(self, request, client):
        if not isinstance(sys.exc_info()[1], ConnectionError):  # the page dropping a request is normal
            super().handle_error(request, client)
