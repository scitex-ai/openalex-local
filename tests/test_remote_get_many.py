#!/usr/bin/env python3
# File: tests/test_remote_get_many.py
"""``RemoteClient`` against a real relay: ``get_many``, ``get`` and year bounds.

A real relay (uvicorn on a free local port) serves a throwaway SQLite corpus.
"""

from __future__ import annotations

import http.server
import json
import threading
import time

import pytest
from _snapshot_fixture import make_snapshot
from openalex_local._build import build_release, promote
from openalex_local._core.api import configure_http, enrich_ids
from openalex_local._remote import RemoteClient
from openalex_local._server import app

uvicorn = pytest.importorskip("uvicorn")


@pytest.fixture
def client(isolated_corpus_env):
    """A client of a real relay on the promoted fixture snapshot."""
    build_release(make_snapshot(isolated_corpus_env / "snap", release="2026-10-14"))
    promote("2026-10-14")
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 30
    while not server.started:
        if not thread.is_alive() or time.monotonic() > deadline:
            raise RuntimeError("the relay did not start")
        time.sleep(0.02)
    port = server.servers[0].sockets[0].getsockname()[1]
    try:
        yield RemoteClient(f"http://127.0.0.1:{port}")
    finally:
        server.should_exit = True
        thread.join(timeout=30)


def test_get_many_returns_the_same_fields_as_get(client):
    # Arrange
    single = client.get("W1")
    # Act
    batch = client.get_many(["W1"])
    # Assert
    assert batch == [single]


def test_enrich_ids_over_http_keeps_the_concepts(client):
    # Arrange
    configure_http(client.base_url)
    # Act
    works = enrich_ids(["W1"])
    # Assert
    assert works[0].concepts == [{"name": "Testing", "score": 0.9}]


def test_year_bounds_reach_the_server(client):
    # Arrange
    # Act
    results = client.search("hippocampus", year_from=2021)
    # Assert
    assert [work.openalex_id for work in results.works] == ["W4"]


@pytest.fixture
def old_relay():
    """The address of a relay that ignores the year bounds, as 0.8 does."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps({"query": "x", "total": 0, "results": []}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield f"http://127.0.0.1:{server.server_address[1]}"
        server.shutdown()


def test_year_bounds_are_an_error_on_an_old_server(old_relay):
    # Arrange
    client = RemoteClient(old_relay)
    # Act
    # Assert
    with pytest.raises(ConnectionError, match="cannot filter by year"):
        client.search("x", year_from=2020)


def test_an_old_server_still_answers_without_year_bounds(old_relay):
    # Arrange
    client = RemoteClient(old_relay)
    # Act
    results = client.search("x")
    # Assert
    assert results.total == 0


def test_an_exact_title_is_found_over_http(client):
    # Arrange
    # Act
    works = client.find_by_title("place CELLS in the hippocampus")
    # Assert
    assert [work.openalex_id for work in works] == ["W4"]


def test_search_many_merges_over_http_and_keeps_server_corpus_dates(client):
    # Arrange
    from openalex_local import search_many

    configure_http(client.base_url)
    # Act
    result = search_many(["neural", "neural or hippocampus"])
    # Assert
    assert (
        [paper.openalex_id for paper in result],
        result.database_version,
        result.last_sync_date,
        result.newest_publication_date,
    ) == (["W1", "W2", "W4"], "2026-10-14", "2026-10-14", "2021-01-01")


def test_http_server_does_not_write_a_search_record(client, tmp_path):
    # Arrange
    from urllib.parse import urlencode
    from urllib.request import urlopen

    before = set(tmp_path.rglob("*"))
    params = urlencode({"q": "neural", "record_path": str(tmp_path / "server.json")})
    # Act
    with urlopen(f"{client.base_url}/works?{params}", timeout=5) as response:
        status = response.status
    # Assert
    assert (status, set(tmp_path.rglob("*"))) == (200, before)


def test_remote_search_record_has_no_paths_or_host(client, tmp_path):
    # Arrange
    from datetime import datetime
    from urllib.parse import urlsplit

    hostname = urlsplit(client.base_url).hostname
    path = tmp_path / "chosen.json"
    before = set(tmp_path.rglob("*"))
    # Act
    default = client.search("neural", limit=1)
    result = client.search("neural", limit=1, record_path=path)
    content = path.read_text()
    record = json.loads(content)
    timestamp = datetime.fromisoformat(record.pop("searched_at"))
    # Assert
    assert (
        default.trace_path,
        result.trace_path,
        "/" in content,
        hostname in content,
        set(tmp_path.rglob("*")) - before,
        record,
        timestamp.utcoffset().total_seconds(),
        path.stat().st_mode & 0o777,
    ) == (
        None,
        str(path.resolve()),
        False,
        False,
        {path},
        {
            "database": "OpenAlex",
            "database_version": "2026-10-14",
            "last_sync_date": "2026-10-14",
            "queries": ["neural"],
            "paper_ids": ["W1"],
        },
        0,
        0o600,
    )
