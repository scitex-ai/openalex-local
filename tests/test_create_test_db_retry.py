#!/usr/bin/env python3
# File: tests/test_create_test_db_retry.py
"""The test-corpus download waits and tries again when the API is busy.

A real local HTTP server gives the refusals; nothing is mocked.
"""

import contextlib
import importlib.util
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.error import HTTPError

import pytest

pytest.importorskip("psycopg")

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "create_test_db.py"


@pytest.fixture(scope="module")
def script():
    spec = importlib.util.spec_from_file_location("create_test_db", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def busy_server():
    """A server that answers with the given codes in turn; yields (url, codes)."""
    codes = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            code = codes.pop(0)
            body = json.dumps({"results": ["work"]}).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/", codes
    server.shutdown()
    server.server_close()


def test_fetch_json_tries_again_after_too_many_requests(script, busy_server):
    # Arrange
    url, codes = busy_server
    codes.extend([429, 503, 200])
    # Act
    data = script.fetch_json(url, waits=(0, 0))
    # Assert
    assert data == {"results": ["work"]}


def test_fetch_json_gives_up_after_the_last_wait(script, busy_server):
    # Arrange
    url, codes = busy_server
    codes.extend([429, 429])
    # Act
    ctx = pytest.raises(HTTPError)
    # Assert
    with ctx:
        script.fetch_json(url, waits=(0,))


def test_fetch_json_does_not_repeat_a_wrong_request(script, busy_server):
    # Arrange
    url, codes = busy_server
    codes.extend([404, 200])
    # Act
    with contextlib.suppress(HTTPError):
        script.fetch_json(url, waits=(0,))
    # Assert
    assert codes == [200]
