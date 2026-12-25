#!/usr/bin/env python3
# File: tests/test_remote_get_many.py
"""``RemoteClient.get_many`` returns the same works as ``RemoteClient.get``.

A real relay (uvicorn on a free local port) serves a throwaway SQLite corpus.
"""

from __future__ import annotations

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
