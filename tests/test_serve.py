"""Tests for the local web server (`lcsc_duckdb.serve`)."""

from __future__ import annotations

import http.client
import json
import threading
from pathlib import Path

import pytest
from test_web_export import _make_export_fixture_db

from lcsc_duckdb.serve import Server


@pytest.fixture(scope="module")
def get(tmp_path_factory: pytest.TempPathFactory):
    tmp: Path = tmp_path_factory.mktemp("serve")
    dist = tmp / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("index")
    (dist / "data.parquet").write_bytes(b"0123456789")
    server = Server(dist, _make_export_fixture_db(tmp), 0)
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
    assert get("/../export_fixture.duckdb")[0] == 404


def test_other_hosts_are_refused(get):
    assert get("/search", Host="example.com")[0] == 403
    assert get("/api/events", method="POST", Host="example.com")[0] == 403
    assert get("/api/events", method="POST") == (204, b"")


def test_head_has_no_body(get):
    assert get("/data.parquet", method="HEAD") == (200, b"")


def test_search(get):
    status, body = get("/api/search?cat=Resistors&f=resistance%3D10k%CE%A9&pkg=0402")
    found = json.loads(body)
    assert status == 200
    assert found["total"] == 1
    assert found["packages"] == ["0402"]
    assert found["parts"][0]["lcsc"] == "C25744"
    assert found["parts"][0]["specs"]["resistance"] == "10kΩ"


def test_bom_lookup_includes_sold_out_parts(get):
    parts = json.loads(get("/api/search?codes=C25744,C2060770,C1")[1])["parts"]
    assert {p["lcsc"]: p["stock"] for p in parts} == {"C25744": 950000, "C2060770": 0}


def test_unreadable_filter_is_a_client_error(get):
    status, body = get("/api/search?f=resistance%3E%3Dnonsense")
    assert status == 400
    assert json.loads(body)["error"]
