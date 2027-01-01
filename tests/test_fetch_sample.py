"""Exercise sample preparation against an invented API response on loopback."""

import json
import warnings
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pytest
from click.testing import CliRunner

from openalex_local._build import sample
from openalex_local._cli.cli import cli


@pytest.fixture
def public_response():
    """Serve an invented response with the same DOI list as the real source."""
    rows = [
        {
            "id": f"https://openalex.org/W{index}",
            "doi": f"https://doi.org/{doi}",
            "title": "A nearby dark companion"
            if index == 1
            else f"An invented paper {index}",
            "publication_date": "2024-05-27",
            "publication_year": 2024,
            "primary_location": {"source": {"display_name": "Example Journal"}},
            "abstract_inverted_index": {"astrometry" if index == 1 else "orbit": [0]},
            "updated_date": updated,
        }
        for index, (doi, updated) in enumerate(sample._DOIS.items(), 1)
    ]

    class OpenAlexFixture(BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps({"results": rows}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with HTTPServer(("127.0.0.1", 0), OpenAlexFixture) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield rows, f"http://127.0.0.1:{server.server_port}/works"
        finally:
            server.shutdown()
            thread.join()


def test_sample_cli_searches_abstract_offline(
    tmp_path, public_response, isolated_corpus_env
):
    # Arrange
    _, source = public_response
    database = sample._fetch_sample(tmp_path / "my sample", source)

    # Act
    result = CliRunner().invoke(
        cli, ["--db", str(database), "search", "astrometry", "--json"]
    )

    # Assert
    assert [work["title"] for work in json.loads(result.output)["works"]] == [
        "A nearby dark companion"
    ]


def test_dry_run_creates_no_folder(tmp_path):
    # Arrange
    folder = tmp_path / "sample"

    # Act
    result = CliRunner().invoke(cli, ["fetch-sample", "--to", str(folder), "--dry-run"])

    # Assert
    assert (result.exit_code, folder.exists()) == (0, False)


def test_declining_does_not_download(tmp_path):
    # Arrange
    folder = tmp_path / "sample"

    # Act
    result = CliRunner().invoke(cli, ["fetch-sample", "--to", str(folder)], input="n\n")

    # Assert
    assert (result.exit_code, folder.exists()) == (1, False)


def test_refuses_to_touch_an_existing_database(tmp_path):
    # Arrange
    database = tmp_path / "openalex.db"
    database.write_bytes(b"existing")

    # Act
    result = CliRunner().invoke(cli, ["fetch-sample", "--to", str(tmp_path), "--yes"])

    # Assert
    assert (result.exit_code, database.read_bytes()) == (1, b"existing")


def test_source_change_warns_and_builds(tmp_path, public_response):
    # Arrange
    rows, source = public_response
    rows[0]["updated_date"] = "2027-01-03"
    folder = tmp_path / "sample"

    # Act
    with warnings.catch_warnings(record=True) as notices:
        result = sample._fetch_sample(folder, source)

    # Assert
    assert (result.is_file(), "updated sample records" in str(notices[0].message)) == (
        True,
        True,
    )


def test_missing_paper_leaves_no_database_and_can_retry(tmp_path, public_response):
    # Arrange
    rows, source = public_response
    removed = rows.pop()
    folder = tmp_path / "sample"

    # Act
    error = ""
    try:
        sample._fetch_sample(folder, source)
    except ValueError as exc:
        error = str(exc)
    was_absent = not folder.exists()
    rows.append(removed)
    result = sample._fetch_sample(folder, source)

    # Assert
    assert ("missing sample DOIs" in error, was_absent, result.is_file()) == (
        True,
        True,
        True,
    )


def test_index_error_never_exposes_a_partial_database(tmp_path, public_response):
    # Arrange
    rows, source = public_response
    rows[1]["id"] = rows[0]["id"]
    folder = tmp_path / "sample"

    # Act
    error = ""
    try:
        sample._fetch_sample(folder, source)
    except ValueError as exc:
        error = str(exc)

    # Assert
    assert (error, list(tmp_path.iterdir())) == (
        "The sample does not have one indexed record per DOI.",
        [],
    )


def test_incomplete_metadata_leaves_no_database(tmp_path, public_response):
    # Arrange
    rows, source = public_response
    rows[0]["primary_location"] = None
    folder = tmp_path / "sample"

    # Act
    error = ""
    try:
        sample._fetch_sample(folder, source)
    except ValueError as exc:
        error = str(exc)

    # Assert
    assert ("incomplete sample metadata" in error, folder.exists()) == (True, False)
