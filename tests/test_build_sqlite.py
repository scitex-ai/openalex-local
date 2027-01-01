#!/usr/bin/env python3
# File: tests/test_build_sqlite.py
"""SQLite (the default backend): build beside, promote, roll back, /info.

Real files in ``tmp_path``, real SQLite, no mocks.
"""

from __future__ import annotations

import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from _snapshot_fixture import make_snapshot, work

from openalex_local import aio
from openalex_local._build import build_release, list_builds, promote, rollback
from openalex_local._core import fts
from openalex_local._core.config import Config
from openalex_local._core.db import get_db
from openalex_local._server import health, info


@pytest.fixture
def served(isolated_corpus_env):
    """The default served path: <SCITEX_DIR>/openalex-local/runtime/openalex.db."""
    return Path(Config.get_target().location)


@pytest.fixture
def built(isolated_corpus_env, served):
    """Release 2026-10-14 built and promoted."""
    snap = make_snapshot(isolated_corpus_env / "snap-1014", release="2026-10-14")
    build_release(snap)
    promote("2026-10-14")
    return served


class TestBuild:
    def test_default_backend_is_sqlite_under_scitex_dir(
        self, served, isolated_corpus_env
    ):
        # Arrange
        expected = (
            isolated_corpus_env
            / "scitex"
            / "openalex-local"
            / "runtime"
            / "openalex.db"
        )
        # Act
        target = Config.get_target()
        # Assert
        assert (target.backend, Path(target.location)) == ("sqlite", expected)

    def test_build_writes_beside_the_served_path_not_to_it(
        self, served, isolated_corpus_env
    ):
        # Arrange
        snap = make_snapshot(isolated_corpus_env / "snap")
        # Act
        summary = build_release(snap)
        # Assert
        assert not served.exists() and summary["location"].endswith(
            "releases/2026-10-14/openalex.db"
        )

    def test_build_summary_counts_reads_deletions_and_works(
        self, served, isolated_corpus_env
    ):
        # Arrange
        snap = make_snapshot(isolated_corpus_env / "snap")
        # Act
        summary = build_release(snap)
        # Assert
        assert (
            summary["records_read"],
            summary["deleted_ids_applied"],
            summary["total_works"],
        ) == (5, 1, 3)

    @pytest.mark.parametrize("name", ["..", "nested/build"])
    def test_build_name_must_stay_beside_the_served_database(
        self, isolated_corpus_env, name
    ):
        # Arrange
        snap = make_snapshot(isolated_corpus_env / "snap")
        # Act
        building = pytest.raises(ValueError, match="a single directory name")
        # Assert
        with building:
            build_release(snap, name=name)

    def test_completed_build_refuses_to_be_rebuilt(self, served, isolated_corpus_env):
        # Arrange
        snap = make_snapshot(isolated_corpus_env / "snap")
        build_release(snap)
        # Act
        rebuilding = pytest.raises(RuntimeError, match="already a completed build")
        # Assert
        with rebuilding:
            build_release(snap)

    def test_build_refuses_a_snapshot_that_fails_its_manifest(
        self, served, isolated_corpus_env
    ):
        # Arrange
        snap = make_snapshot(isolated_corpus_env / "snap")
        next(snap.glob("updated_date=2026-02-01/*.gz")).unlink()
        # Act
        building = pytest.raises(RuntimeError, match="does not match its manifest")
        # Assert
        with building:
            build_release(snap)

    def test_build_without_manifest_needs_an_explicit_release(
        self, served, isolated_corpus_env
    ):
        # Arrange
        snap = make_snapshot(isolated_corpus_env / "snap")
        (snap / "manifest.json").unlink()
        # Act
        building = pytest.raises(ValueError, match="no release date")
        # Assert
        with building:
            build_release(snap)


class TestLookupAndSearch:
    def test_newest_partition_copy_wins(self, built):
        # Arrange
        db = get_db()
        # Act
        row = db.get_work_by_doi("10.1000/w2")
        # Assert
        assert row["title"] == "Hippocampal memory consolidation"

    def test_deleted_id_is_absent(self, built):
        # Arrange
        db = get_db()
        # Act
        row = db.get_work("W3")
        # Assert
        assert row is None

    def test_lookup_by_id_decodes_json_and_bool_columns(self, built):
        # Arrange
        db = get_db()
        # Act
        row = db.get_work("W1")
        # Assert
        assert (row["authors"], row["is_oa"]) == (["Ada Lovelace"], True)

    def test_search_matches_stemmed_words_and_excludes(self, built):
        # Arrange
        query = "hippocampus -place"
        # Act
        result = fts.search(query)
        # Assert
        assert [w.openalex_id for w in result.works] == ["W2"]

    def test_search_does_not_return_a_deleted_work(self, built):
        # Arrange
        query = "neural"
        # Act
        ids = fts.search_ids(query)
        # Assert
        assert ids == ["W1"]


class TestInfoAndHealth:
    def test_info_reports_backend_release_and_counts(self, built):
        # Arrange
        expected = ("sqlite", "2026-10-14", 3, 3)
        # Act
        report = info()
        # Assert
        assert (
            report["backend"],
            report["release"],
            report["total_works"],
            report["fts_indexed"],
        ) == expected

    def test_health_reports_healthy_sqlite(self, built):
        # Arrange
        expected = ("healthy", "sqlite")
        # Act
        report = health()
        # Assert
        assert (report["status"], report["backend"]) == expected

    def test_info_without_a_corpus_reports_error_not_exception(self, served):
        # Arrange
        missing = served
        # Act
        report = info() if not missing.exists() else {"status": "corpus exists"}
        # Assert
        assert report["status"] == "error"


class TestPromoteAndRollback:
    def _second_release(self, root: Path) -> None:
        extra = [
            work(
                "W5",
                "Grid cells",
                "Grid cells in entorhinal cortex.",
                "10.1000/w5",
                2022,
            )
        ]
        build_release(
            make_snapshot(root / "snap-0114", release="2027-01-13", extra=extra)
        )

    def test_served_path_is_a_relative_symlink(self, built):
        # Arrange
        link = built
        # Act
        dest = os.readlink(link)
        # Assert
        assert dest == "releases/2026-10-14/openalex.db"

    def test_promote_switches_release_and_keeps_previous(
        self, built, isolated_corpus_env
    ):
        # Arrange
        self._second_release(isolated_corpus_env)
        # Act
        result = promote("2027-01-13")
        # Assert
        assert (info()["release"], Path(result["previous"]).parent.name) == (
            "2027-01-13",
            "2026-10-14",
        )

    def test_open_connection_follows_a_promote(self, built, isolated_corpus_env):
        # Arrange: the server thread already holds a connection to 2026-10-14
        before = get_db().get_work("W5")
        self._second_release(isolated_corpus_env)
        # Act
        promote("2027-01-13")
        # Assert
        assert (before, get_db().get_work("W5")["title"]) == (None, "Grid cells")

    def test_async_connection_follows_a_promote(self, built, isolated_corpus_env):
        # Arrange
        self._second_release(isolated_corpus_env)

        async def read_before_and_after_promotion():
            asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(1))
            before = await aio.get("W5")
            promote("2027-01-13")
            return before, await aio.get("W5")

        # Act
        before, after = asyncio.run(read_before_and_after_promotion())
        # Assert
        assert (before, after.title) == (None, "Grid cells")

    def test_rollback_restores_the_previous_release(self, built, isolated_corpus_env):
        # Arrange
        self._second_release(isolated_corpus_env)
        promote("2027-01-13")
        # Act
        rollback()
        # Assert
        assert (info()["release"], get_db().get_work("W5")) == ("2026-10-14", None)

    def test_second_promote_refuses_to_drop_previous_implicitly(
        self, built, isolated_corpus_env
    ):
        # Arrange
        self._second_release(isolated_corpus_env)
        promote("2027-01-13")
        build_release(make_snapshot(isolated_corpus_env / "s3", release="2027-04-14"))
        # Act
        promoting = pytest.raises(RuntimeError, match="kept for rollback")
        # Assert
        with promoting:
            promote("2027-04-14")

    def test_drop_previous_deletes_the_oldest_release(self, built, isolated_corpus_env):
        # Arrange
        self._second_release(isolated_corpus_env)
        promote("2027-01-13")
        build_release(make_snapshot(isolated_corpus_env / "s3", release="2027-04-14"))
        # Act
        result = promote("2027-04-14", drop_previous=True)
        # Assert
        assert (
            Path(result["dropped"]).parent.name == "2026-10-14"
            and not Path(result["dropped"]).exists()
        )

    def test_incomplete_build_cannot_be_promoted(self, built, isolated_corpus_env):
        # Arrange
        partial = built.parent / "releases" / "half" / "openalex.db"
        partial.parent.mkdir(parents=True)
        partial.write_bytes(b"")
        # Act
        promoting = pytest.raises(RuntimeError, match="not complete")
        # Assert
        with promoting:
            promote("half")

    def test_regular_file_served_path_is_adopted_without_copy(
        self, built, isolated_corpus_env
    ):
        # Arrange: turn the served symlink into a 0.7.x-style regular file
        real = built.resolve()
        built.unlink()
        os.link(real, built)
        self._second_release(isolated_corpus_env)
        # Act
        result = promote("2027-01-13")
        # Assert
        assert (
            Path(result["previous"]).parent.name.startswith("_adopted-")
            and os.stat(result["previous"]).st_ino == real.stat().st_ino
        )

    def test_list_builds_shows_roles(self, built, isolated_corpus_env):
        # Arrange
        self._second_release(isolated_corpus_env)
        promote("2027-01-13")
        # Act
        roles = sorted(row["role"] for row in list_builds())
        # Assert
        assert roles == ["build", "build", "previous", "served"]


# EOF


def test_search_reports_corpus_freshness_even_without_matches(built):
    # Arrange
    expected = {
        "database_version": "2026-10-14",
        "last_sync_date": "2026-10-14",
        "newest_publication_date": "2021-01-01",
    }
    # Act
    result = fts.search("nohit")
    # Assert
    assert (result.total, result.corpus_metadata()) == (0, expected)


def test_search_year_filter_does_not_change_corpus_freshness(built):
    # Arrange
    expected = "2021-01-01"
    # Act
    result = fts.search("neural", year_to=2019)
    # Assert
    assert result.newest_publication_date == expected


def test_search_reads_publication_date_from_an_older_corpus(built):
    # Arrange
    from openalex_local._core.db import Database

    with Database(readonly=False) as db:
        db.execute("DELETE FROM _metadata WHERE key = %s", ("newest_publication_date",))
    # Act
    result = fts.search("neural")
    # Assert
    assert result.newest_publication_date == "2021-01-01"


def test_search_without_record_path_creates_no_file(built, tmp_path):
    # Arrange
    from click.testing import CliRunner

    from openalex_local import search, search_many
    from openalex_local._cli.cli import cli

    before = set(tmp_path.rglob("*"))
    # Act
    search("neural")
    search_many(["neural", "hippocampus"])
    asyncio.run(aio.search("neural"))
    response = CliRunner().invoke(cli, ["search", "neural"])
    # Assert
    assert (response.exit_code, set(tmp_path.rglob("*"))) == (0, before)


def test_search_trace_is_a_clew_run_output(built, pg_dsn):
    # Arrange
    from openalex_local import search

    clew = pytest.importorskip("scitex_clew")
    # Act
    with clew.project_store(pg_dsn, project_scope=str(built.parent)):
        with clew.session() as run:
            result = search("neural", record_path=built.parent / "clew.json")
        chain = clew.chain(result.trace_path)
    # Assert
    assert [entry.session_id for entry in chain.runs] == [run.session_id]


def test_search_many_merges_by_openalex_id_in_query_order(built, tmp_path):
    # Arrange
    import json
    from openalex_local import search_many

    queries = ["hippocampus", "neural or hippocampus", "hippocampus"]
    path = tmp_path / "batch.json"
    before = set(tmp_path.rglob("*"))
    # Act
    results = search_many(queries, record_path=path)
    trace = json.loads(path.read_text())
    # Assert
    assert (
        [paper.openalex_id for paper in results],
        results.total,
        trace["queries"],
        trace["paper_ids"],
        set(tmp_path.rglob("*")) - before,
    ) == (["W2", "W4", "W1"], 3, queries, ["W2", "W4", "W1"], {path})


def test_search_many_limits_each_query_and_filters_by_year(built):
    # Arrange
    from openalex_local import search_many

    # Act
    results = search_many(["neural", "hippocampus"], limit=1, year_from=2020)
    # Assert
    assert [paper.openalex_id for paper in results] == ["W2"]


def test_mcp_search_merges_a_list_of_expressions(built):
    # Arrange
    import json
    from openalex_local._cli.mcp_server import search

    # Act
    result = json.loads(search(["neural", "neural or hippocampus"]))
    # Assert
    assert [paper["openalex_id"] for paper in result["works"]] == ["W1", "W2", "W4"]


def test_async_search_many_can_merge(built):
    # Arrange
    queries = ["neural", "neural or hippocampus"]
    # Act
    result = asyncio.run(aio.search_many(queries, merge=True))
    # Assert
    assert [paper.openalex_id for paper in result] == ["W1", "W2", "W4"]


def test_cli_search_merges_additional_expressions(built):
    # Arrange
    import json
    from click.testing import CliRunner
    from openalex_local._cli.cli import cli

    # Act
    path = built.parent / "cli-record.json"
    response = CliRunner().invoke(
        cli,
        [
            "search",
            "neural",
            "--also",
            "neural or hippocampus",
            "--json",
            "--record",
            str(path),
        ],
    )
    # Assert
    assert (
        [paper["openalex_id"] for paper in json.loads(response.output)["works"]],
        json.loads(path.read_text())["paper_ids"],
    ) == (["W1", "W2", "W4"], ["W1", "W2", "W4"])
