"""Tests for the local web server (`lcsc_duckdb.serve`)."""

from __future__ import annotations

import http.client
import threading
from pathlib import Path

import pytest

from lcsc_duckdb.serve import Server


@pytest.fixture(scope="module")
def get(tmp_path_factory: pytest.TempPathFactory):
    tmp: Path = tmp_path_factory.mktemp("serve")
    dist = tmp / "dist"
    dist.mkdir()
    (tmp / "private.txt").write_text("private")
    (dist / "index.html").write_text("index")
    (dist / "data.parquet").write_bytes(b"0123456789")
    server = Server(dist, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def request(path: str, method: str = "GET", **headers: str) -> tuple[int, bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
        conn.request(method, path, headers=headers)
        reply = conn.getresponse()
        body = reply.read()
        conn.close()
        return reply.status, body

    yield request
    server.shutdown()
    server.server_close()


def test_files_and_ranges(get):
    assert get("/search?category=x") == (200, b"index")
    assert get("/data.parquet", Range="bytes=2-4") == (206, b"234")
    assert get("/data.parquet", Range="bytes=-3") == (206, b"789")
    assert get("/data.parquet", Range="bytes=20-")[0] == 416
    assert get("/missing")[0] == 404
    assert get("/../private.txt")[0] == 404


def test_other_hosts_are_refused(get):
    assert get("/search", Host="example.com")[0] == 403
    assert get("/api/events", method="POST", Host="example.com")[0] == 403
    assert get("/api/events", method="POST") == (204, b"")


def test_head_has_no_body(get):
    assert get("/data.parquet", method="HEAD") == (200, b"")
