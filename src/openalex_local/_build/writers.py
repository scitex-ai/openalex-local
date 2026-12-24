#!/usr/bin/env python3
# File: src/openalex_local/_build/writers.py
"""Write a NEW corpus from parsed rows — one writer per backend.

A writer only ever opens a build location (``releases/<name>/openalex.db`` or
schema ``<served>__b<release>``), never the served corpus. It is resumable:
each partition file is written in ONE transaction together with its row in
``_build_progress``, so after a crash a file is either fully present or
absent and the rerun continues from the next one.

Rows are UPSERTED on ``openalex_id``, newest partition last, so a work that
appears in two partitions keeps its newest copy. (0.7.x kept the OLDEST,
via ``INSERT OR IGNORE``.) Secondary and full-text indexes are created once,
after the load, which is several times faster than maintaining them per row.

TODO(measure): PostgreSQL loads with batched upserts (about 3.5k rows/s on a
50k-row sample). COPY into an unlogged staging table plus one
``INSERT ... SELECT DISTINCT ON`` may be several times faster; measure it
on a full release before switching.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .._core.backends import backend_for
from .._core.backends.base import META_TABLE
from .._core.target import CorpusTarget
from . import schema_postgres as pg_schema
from . import schema_sqlite as sqlite_schema

__all__ = ["BuildWriter", "open_writer"]

COLUMNS = pg_schema.WORKS_COLUMNS

PROGRESS_DDL = """
CREATE TABLE IF NOT EXISTS _build_progress (
    file_path TEXT PRIMARY KEY,
    records_processed INTEGER
)
"""

_DELETE_BATCH = 10_000


def _upsert_assignments(excluded: str) -> str:
    return ", ".join(f"{c} = {excluded}.{c}" for c in COLUMNS if c != "openalex_id")


class BuildWriter:
    """Shared driver; subclasses supply the engine-specific statements."""

    def __init__(self, target: CorpusTarget):
        self.target = target
        self.backend = backend_for(target)
        self.conn = self._open()

    # -- engine hooks -------------------------------------------------------

    def _open(self) -> Any:  # pragma: no cover - abstract
        raise NotImplementedError

    def _insert_sql(self) -> str:  # pragma: no cover - abstract
        raise NotImplementedError

    def _row(self, record: dict[str, Any]) -> tuple:
        return tuple(record[c] for c in COLUMNS)

    def finish(self) -> dict[str, int]:  # pragma: no cover - abstract
        raise NotImplementedError

    # -- shared ---------------------------------------------------------------

    def _q(self, sql: str) -> str:
        return sql if self.backend.name == "postgresql" else sql.replace("%s", "?")

    def read_meta(self) -> dict[str, str]:
        return self.backend.read_meta(self.conn)

    def write_meta(self, values: dict[str, Any]) -> None:
        self.backend.write_meta(self.conn, values)

    def done_files(self) -> set[str]:
        rows = self.conn.execute("SELECT file_path FROM _build_progress").fetchall()
        return {r["file_path"] for r in rows}

    def records_written(self) -> int:
        row = self.conn.execute(
            "SELECT COALESCE(SUM(records_processed), 0) AS n FROM _build_progress"
        ).fetchone()
        return int(row["n"])

    def write_file(
        self, key: str, records: Iterable[dict[str, Any]], batch_size: int
    ) -> int:
        """Upsert one partition's rows and mark it done, atomically."""
        sql = self._insert_sql()
        count = 0
        batch: list[tuple] = []
        with self._transaction():
            cur = self.conn.cursor()
            for record in records:
                batch.append(self._row(record))
                count += 1
                if len(batch) >= batch_size:
                    cur.executemany(sql, batch)
                    batch = []
            if batch:
                cur.executemany(sql, batch)
            cur.execute(
                self._q(
                    "INSERT INTO _build_progress (file_path, records_processed) "
                    "VALUES (%s, %s)"
                ),
                (key, count),
            )
        return count

    def delete_ids(self, ids: Iterable[str]) -> int:
        """Remove merged/deleted works; returns how many rows went."""
        sql = self._q("DELETE FROM works WHERE openalex_id = %s")
        removed = 0
        batch: list[tuple] = []
        with self._transaction():
            cur = self.conn.cursor()
            for work_id in ids:
                batch.append((work_id,))
                if len(batch) >= _DELETE_BATCH:
                    removed += self._delete(cur, sql, batch)
                    batch = []
            if batch:
                removed += self._delete(cur, sql, batch)
        return removed

    def _delete(self, cur, sql: str, batch: list[tuple]) -> int:
        before = self._changes()
        cur.executemany(sql, batch)
        return self._changes() - before if before is not None else max(cur.rowcount, 0)

    def _changes(self):
        return None

    def count_works(self) -> int:
        return int(self.conn.execute("SELECT COUNT(*) AS n FROM works").fetchone()["n"])

    def close(self) -> None:
        if self.conn is not None:
            self.conn.close()
            self.conn = None


class SQLiteWriter(BuildWriter):
    def _open(self):
        conn = self.backend.connect(self.target, readonly=False)
        conn.isolation_level = None  # explicit BEGIN/COMMIT below
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.execute("PRAGMA temp_store = MEMORY")
        conn.execute("PRAGMA cache_size = -1048576")  # 1 GiB  # stx-allow: STX-NL001
        conn.executescript(sqlite_schema.WORKS_DDL + PROGRESS_DDL + ";")
        conn.execute(
            f"CREATE TABLE IF NOT EXISTS {META_TABLE} (key TEXT PRIMARY KEY, value TEXT)"
        )
        return conn

    def _transaction(self):
        return _SQLiteTxn(self.conn)

    def _changes(self):
        return self.conn.total_changes

    def _insert_sql(self) -> str:
        cols = ", ".join(COLUMNS)
        marks = ", ".join("?" for _ in COLUMNS)
        return (
            f"INSERT INTO works ({cols}) VALUES ({marks}) "
            f"ON CONFLICT(openalex_id) DO UPDATE SET {_upsert_assignments('excluded')}"
        )

    def finish(self) -> dict[str, int]:
        self.conn.executescript(sqlite_schema.WORKS_INDEXES_DDL)
        self.conn.execute("DROP TABLE IF EXISTS works_fts")
        self.conn.executescript(sqlite_schema.FTS_DDL)
        self.conn.execute(sqlite_schema.FTS_REBUILD)
        self.conn.execute("ANALYZE")
        total = self.count_works()
        fts = self.conn.execute(
            "SELECT COUNT(*) AS n FROM works_fts_docsize"
        ).fetchone()["n"]
        return {"total_works": total, "fts_total_indexed": int(fts)}

    def seal(self) -> None:
        """Leave one self-contained file: no ``-wal`` beside it."""
        self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        self.conn.execute("PRAGMA journal_mode = DELETE")


class _SQLiteTxn:
    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        self.conn.execute("BEGIN")
        return self

    def __exit__(self, exc_type, exc, tb):
        self.conn.execute("ROLLBACK" if exc_type else "COMMIT")
        return False


class PostgresWriter(BuildWriter):
    def _open(self):
        import psycopg

        with psycopg.connect(self.target.location, autocommit=True) as admin:
            admin.execute(f"CREATE SCHEMA IF NOT EXISTS {self.target.schema}")
        conn = self.backend.connect(self.target, readonly=False)
        conn.execute(pg_schema.WORKS_DDL)
        conn.execute(PROGRESS_DDL)
        conn.execute(
            f"CREATE TABLE IF NOT EXISTS {META_TABLE} (key TEXT PRIMARY KEY, value TEXT)"
        )
        return conn

    def _transaction(self):
        return self.conn.transaction()

    def _insert_sql(self) -> str:
        cols = ", ".join(COLUMNS)
        marks = ", ".join("%s" for _ in COLUMNS)
        vector = pg_schema.search_vector_expression(title="%s", abstract="%s")
        return (
            f"INSERT INTO works ({cols}, search_vector) VALUES ({marks}, {vector}) "
            f"ON CONFLICT (openalex_id) DO UPDATE SET {_upsert_assignments('EXCLUDED')}, "
            "search_vector = EXCLUDED.search_vector"
        )

    def _row(self, record: dict[str, Any]) -> tuple:
        return super()._row(record) + (record["title"], record["abstract"])

    def finish(self) -> dict[str, int]:
        self.conn.execute(pg_schema.WORKS_INDEXES_DDL)
        self.conn.execute(pg_schema.FTS_INDEX_DDL)
        self.conn.execute("ANALYZE works")
        total = self.count_works()
        fts = self.conn.execute(
            "SELECT COUNT(*) AS n FROM works WHERE search_vector IS NOT NULL"
        ).fetchone()["n"]
        return {"total_works": total, "fts_total_indexed": int(fts)}

    def seal(self) -> None:
        return None


def open_writer(target: CorpusTarget) -> BuildWriter:
    """The writer for ``target``'s backend (creates the location)."""
    if target.is_sqlite:
        return SQLiteWriter(target)
    return PostgresWriter(target)


# EOF
