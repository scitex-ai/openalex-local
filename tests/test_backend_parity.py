#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# File: tests/test_backend_parity.py
"""PostgreSQL backend, and the same answers from both backends.

The same fixture snapshot is built into SQLite and into a disposable
PostgreSQL (``pg_dsn``: the CI service container or a private ``initdb``
cluster — never a shared store). Every test uses its own schema prefix and
drops it afterwards.
"""

from __future__ import annotations

import socket
import uuid

import pytest

from _pool_like_proxy import pool_like_proxy  # noqa: E402
from _snapshot_fixture import make_snapshot, work
from conftest import scoped_env
from openalex_local._build import build_release, list_builds, promote, rollback
from openalex_local._core import fts
from openalex_local._core.config import Config
from openalex_local._core.db import Database, close_db, get_db
from openalex_local._core.target import CorpusTarget
from openalex_local._core.titles import find_by_title
from openalex_local._server import health, info

pytest.importorskip("psycopg")

FIELDS = (
    "openalex_id",
    "doi",
    "title",
    "abstract",
    "year",
    "authors",
    "is_oa",
    "cited_by_count",
)
QUERIES = [
    "neural",
    "hippocampus",
    "memory",
    '"place cells"',
    "hippocampus -place",
    "memory or navigation",
    "cells",
    "networks",
]


@pytest.fixture
def pg_served(pg_dsn, isolated_corpus_env):
    """Configure the postgresql backend on a private served schema."""
    import psycopg

    schema = f"oat_{uuid.uuid4().hex[:10]}"
    env = {
        "OPENALEX_LOCAL_BACKEND": "postgresql",
        "OPENALEX_LOCAL_PG_DSN": pg_dsn,
        "OPENALEX_LOCAL_PG_SCHEMA": schema,
    }
    with scoped_env(env):
        Config.reset()
        try:
            yield Config.get_target()
        finally:
            close_db()
            Config.reset()
    with psycopg.connect(pg_dsn, autocommit=True) as conn:
        rows = conn.execute(
            "SELECT schema_name FROM information_schema.schemata WHERE schema_name LIKE %s",
            (schema + "%",),
        ).fetchall()
        for (name,) in rows:
            conn.execute(f"DROP SCHEMA {name} CASCADE")


@pytest.fixture
def both(pg_served, isolated_corpus_env):
    """(sqlite Database, postgresql Database) on the same promoted build."""
    snap = make_snapshot(isolated_corpus_env / "snap", release="2026-10-14")
    lite = CorpusTarget("sqlite", str(isolated_corpus_env / "lite" / "openalex.db"))
    build_release(snap, target=lite)
    promote("2026-10-14", target=lite)
    build_release(snap)
    promote("2026-10-14")
    with Database(target=lite) as a, Database(target=pg_served) as b:
        yield a, b


def _fields(row):
    return None if row is None else {k: row[k] for k in FIELDS}


class TestParity:
    @pytest.mark.parametrize("wid", ["W1", "W2", "W3", "W4"])
    def test_lookup_by_id_is_identical_on_both_backends(self, both, wid):
        # Arrange
        lite, pg = both
        # Act
        pair = (_fields(lite.get_work(wid)), _fields(pg.get_work(wid)))
        # Assert
        assert pair[0] == pair[1]

    @pytest.mark.parametrize("doi", ["10.1000/w1", "10.1000/w2", "10.1000/w3"])
    def test_lookup_by_doi_is_identical_on_both_backends(self, both, doi):
        # Arrange
        lite, pg = both
        # Act
        pair = (_fields(lite.get_work_by_doi(doi)), _fields(pg.get_work_by_doi(doi)))
        # Assert
        assert pair[0] == pair[1]

    @pytest.mark.parametrize("query", QUERIES)
    def test_search_returns_the_same_works_on_both_backends(self, both, query):
        # Arrange
        lite, pg = both
        # Act
        pair = (fts.search_ids(query, db=lite), fts.search_ids(query, db=pg))
        # Assert
        assert pair[0] == pair[1]

    @pytest.mark.parametrize("query", QUERIES)
    def test_search_total_is_the_same_on_both_backends(self, both, query):
        # Arrange
        lite, pg = both
        # Act
        pair = (fts.count(query, db=lite), fts.count(query, db=pg))
        # Assert
        assert pair[0] == pair[1]

    @pytest.mark.parametrize(
        "years, found",
        [
            ({"year_from": 2021}, ["W4"]),
            ({"year_to": 2020}, ["W2"]),
            ({"year_from": 2020, "year_to": 2021}, ["W2", "W4"]),
            ({"year_from": 2022}, []),
        ],
    )
    def test_year_bounds_hold_on_both_backends(self, both, years, found):
        # Arrange
        # Act
        results = [fts.search("hippocampus", db=db, **years) for db in both]
        # Assert
        assert [([w.openalex_id for w in r.works], r.total) for r in results] == [
            (found, len(found))
        ] * 2

    def test_a_count_keeps_the_year_bounds_on_both_backends(self, both):
        # Arrange
        # Act
        counts = [fts.count("hippocampus", db=db, year_from=2021) for db in both]
        # Assert
        assert counts == [1, 1]

    def test_recorded_counts_are_the_same_on_both_backends(self, both):
        # Arrange
        keys = (
            "release",
            "total_works",
            "fts_total_indexed",
            "records_read",
            "deleted_ids_applied",
        )
        lite, pg = both
        # Act
        pair = [{k: db.meta()[k] for k in keys} for db in (lite, pg)]
        # Assert
        assert pair[0] == pair[1]


class TestPostgres:
    def _second_release(self, root) -> None:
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
            make_snapshot(root / "snap-0113", release="2027-01-13", extra=extra)
        )

    @pytest.fixture
    def served(self, pg_served, isolated_corpus_env):
        build_release(make_snapshot(isolated_corpus_env / "snap", release="2026-10-14"))
        promote("2026-10-14")
        return pg_served

    def test_build_goes_to_its_own_schema(self, pg_served, isolated_corpus_env):
        # Arrange
        snap = make_snapshot(isolated_corpus_env / "snap", release="2026-10-14")
        # Act
        summary = build_release(snap)
        # Assert
        assert f"schema {pg_served.schema}__b20261014" in summary["location"]

    def test_info_reports_postgresql_and_release(self, served):
        # Arrange
        expected = ("postgresql", "2026-10-14", 3)
        # Act
        report = info()
        # Assert
        assert (report["backend"], report["release"], report["total_works"]) == expected

    def test_info_and_health_never_show_the_password(self, served):
        # Arrange
        reports = (info(), health())
        # Act
        shown = " ".join(str(r.get("database")) for r in reports)
        # Assert
        assert ":postgres@" not in shown and "password=" not in shown.replace(
            "password=***", ""
        )

    def test_reading_leaves_no_setting_on_the_session(self, served):
        # Arrange
        import psycopg

        names = ("default_transaction_read_only", "search_path")
        with psycopg.connect(get_db().dsn) as fresh:
            untouched = [fresh.execute(f"SHOW {n}").fetchone()[0] for n in names]
        # Act
        get_db().get_work("W1")
        left = [get_db().conn.execute(f"SHOW {n}").fetchone()[n] for n in names]
        # Assert
        assert left == untouched

    def test_a_connection_for_reading_refuses_to_write(self, served):
        # Arrange
        import psycopg

        db = get_db()
        # Act
        try:
            db.execute("DELETE FROM works")
            refused = False
        except psycopg.errors.ReadOnlySqlTransaction:
            refused = True
        # Assert
        assert (refused, info()["total_works"]) == (True, 3)

    def test_a_failed_statement_does_not_stop_the_next(self, served):
        # Arrange
        import psycopg

        try:
            get_db().execute("SELECT 1 FROM no_such_table")
        except psycopg.errors.UndefinedTable:
            pass
        # Act
        found = get_db().get_work("W1")
        # Assert
        assert found is not None

    @pytest.fixture
    def pooled(self, served):
        """The served corpus, reached through something like a pool."""
        from psycopg.conninfo import conninfo_to_dict, make_conninfo

        parts = conninfo_to_dict(served.location)
        host, port = parts.get("host") or "localhost", int(parts.get("port") or 5432)

        def open_server():
            if host.startswith("/"):
                sock = socket.socket(socket.AF_UNIX)
                sock.connect(f"{host}/.s.PGSQL.{port}")
                return sock
            return socket.create_connection((host, port))

        with pool_like_proxy(open_server) as port_here:
            parts |= {"host": "127.0.0.1", "port": port_here}
            parts.pop("hostaddr", None)
            yield CorpusTarget("postgresql", make_conninfo(**parts), served.schema)

    def test_reading_works_through_a_pool(self, pooled):
        # Arrange
        with Database(target=pooled) as db:
            # Act
            found = db.get_work("W1")
        # Assert
        assert found["openalex_id"] == "W1"

    def test_building_refuses_a_pool(self, pooled):
        # Arrange
        reason = ""
        # Act
        try:
            Database(target=pooled, readonly=False).close()
        except RuntimeError as exc:
            reason = str(exc)
        # Assert
        assert "connection pool" in reason

    def test_promote_switches_and_open_connection_follows(
        self, served, isolated_corpus_env
    ):
        # Arrange
        before = get_db().get_work("W5")
        self._second_release(isolated_corpus_env)
        # Act
        promote("2027-01-13")
        # Assert
        assert (before, get_db().get_work("W5")["title"], info()["release"]) == (
            None,
            "Grid cells",
            "2027-01-13",
        )

    def test_rollback_restores_the_previous_schema(self, served, isolated_corpus_env):
        # Arrange
        self._second_release(isolated_corpus_env)
        promote("2027-01-13")
        # Act
        rollback()
        # Assert
        assert (info()["release"], get_db().get_work("W5")) == ("2026-10-14", None)

    def test_second_promote_refuses_to_drop_previous_implicitly(
        self, served, isolated_corpus_env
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

    def test_drop_previous_drops_the_oldest_schema(self, served, isolated_corpus_env):
        # Arrange
        self._second_release(isolated_corpus_env)
        promote("2027-01-13")
        build_release(make_snapshot(isolated_corpus_env / "s3", release="2027-04-14"))
        promote("2027-04-14", drop_previous=True)
        # Act
        releases = sorted((r["role"], r["release"]) for r in list_builds())
        # Assert
        assert releases == [("previous", "2027-01-13"), ("served", "2027-04-14")]

    def test_incomplete_build_cannot_be_promoted(self, served, pg_served):
        # Arrange
        import psycopg

        with psycopg.connect(pg_served.location, autocommit=True) as conn:
            conn.execute(f"CREATE SCHEMA {pg_served.schema}__bhalf")
        # Act
        promoting = pytest.raises(RuntimeError, match="not complete")
        # Assert
        with promoting:
            promote("half")

# ---------- exact titles ----------

TITLES = {
    "W10": "A protein data bank for teaching",
    "W11": "Growth of the protein data bank",
    "W12": "Protein Data Bank",
    "W13": "Protein data bank formats",
    "W14": "Protein data bank?",
}


@pytest.fixture
def titled(pg_served, isolated_corpus_env):
    """Both backends with five works that match "protein data bank"."""
    extra = [work(wid, title, "", None, 2020) for wid, title in TITLES.items()]
    snap = make_snapshot(isolated_corpus_env / "snap", extra=extra)
    lite = CorpusTarget("sqlite", str(isolated_corpus_env / "lite" / "openalex.db"))
    for options in ({"target": lite}, {}):
        build_release(snap, **options)
        promote("2026-10-14", **options)
    with Database(target=lite) as a, Database(target=pg_served) as b:
        yield a, b


@pytest.fixture
def titled_before_hashes(titled):
    """The same corpora as an earlier version left them: no hash version."""
    for db in titled:
        with Database(target=db.target, readonly=False) as writer:
            writer.backend.write_meta(writer.conn, {"title_hash_version": ""})
            writer.conn.commit()
    return titled


def _ids(works):
    return [work.openalex_id for work in works]


@pytest.mark.parametrize("title", ["protein data bank", "PROTEIN: Data-Bank!"])
def test_an_exact_title_is_found_on_both_backends(titled, title):
    # Arrange
    # Act
    found = [_ids(find_by_title(title, db=db)) for db in titled]
    # Assert
    assert found == [["W12", "W14"]] * 2


def test_an_exact_title_is_found_without_hashes(titled_before_hashes):
    # Arrange
    # Act
    found = [
        _ids(find_by_title("protein data bank", db=db)) for db in titled_before_hashes
    ]
    # Assert
    assert found == [["W12", "W14"]] * 2


@pytest.mark.parametrize("title", ["protein data", "?", ""])
def test_a_part_of_a_title_is_not_an_exact_title(titled, title):
    # Arrange
    # Act
    found = [find_by_title(title, db=db) for db in titled]
    # Assert
    assert found == [[], []]


@pytest.mark.parametrize(
    "limit, offset, page",
    [
        (20, 0, ["W12", "W14", "W10", "W11", "W13"]),
        (3, 1, ["W14", "W10", "W11"]),
        (1, 2, ["W10"]),
        (2, 4, ["W13"]),
        (2, 5, []),
    ],
)
def test_a_search_lists_exact_titles_first(titled, limit, offset, page):
    # Arrange
    # Act
    results = [fts.search("protein data bank", limit, offset, db=db) for db in titled]
    # Assert
    assert [(_ids(r.works), r.total) for r in results] == [(page, 5)] * 2


def test_a_search_without_hashes_keeps_the_plain_order(titled_before_hashes):
    # Arrange
    # Act
    found = [
        _ids(fts.search("protein data bank", db=db).works)
        for db in titled_before_hashes
    ]
    # Assert
    assert found == [["W10", "W11", "W12", "W13", "W14"]] * 2


# EOF
