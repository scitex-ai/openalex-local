#!/usr/bin/env python3
# File: src/openalex_local/_core/backends/postgres.py
"""PostgreSQL backend: the corpus is one schema.

LAYOUT OF SIDE-BY-SIDE BUILDS
-----------------------------
With the served schema configured as ``openalex``::

    openalex             the served corpus
    openalex__previous   the corpus served before the last promote
    openalex__b20261014  a staged build of the 2026-10-14 release

A build writes only into its own schema. ``promote`` renames schemas inside
one transaction, so a reader resolves ``works`` to the old corpus or the new
one and never to nothing. ``search_path`` names the served schema, so an open
connection follows a promote on its next statement without reconnecting.

NO SESSION SETTINGS WHEN READING
--------------------------------
Behind a connection pool, a plain ``SET`` stays on the shared server
connection and reaches whoever gets it next: a read-only setting left there
makes the writes of other programs fail. So every read runs in a transaction
of its own, which carries its settings and ends with them. Building needs one
session for many statements; it refuses a pool (``use_schema``).

Full-text search is ``works.search_vector`` (``tsvector``, GIN-indexed),
matched with ``websearch_to_tsquery``.
"""

from __future__ import annotations

import re
from typing import Any

from ..target import CorpusTarget, validate_schema
from .base import META_TABLE, Backend, BuildSlot

__all__ = ["TEXT_SEARCH_CONFIG", "PostgresBackend", "use_schema"]

#: The text-search configuration the index is built with. Matching MUST use
#: the same one, or a query stems differently and misses rows that exist.
TEXT_SEARCH_CONFIG = "english"

PREVIOUS_SUFFIX = "__previous"
BUILD_INFIX = "__b"
_SWAP_SUFFIX = "__swap"


def build_schema_name(served: str, name: str) -> str:
    """``openalex__b20261014`` for build ``2026-10-14`` of ``openalex``."""
    suffix = re.sub(r"[^a-z0-9]", "", name.lower())
    if not suffix:
        raise ValueError(f"build name {name!r} has no usable characters")
    return validate_schema(f"{served}{BUILD_INFIX}{suffix}")


def use_schema(conn: Any, schema: str) -> None:
    """Set ``search_path`` for the whole session. Refuses a connection pool.

    A pool answers a new client before it gives it a server connection, with a
    process number of its own.
    """
    cur = conn.execute("SELECT pg_backend_pid() AS pid")
    row = cur.fetchone()
    pid = row["pid"] if isinstance(row, dict) else row[0]
    if pid != conn.info.backend_pid:
        raise RuntimeError(
            "This DSN leads to a connection pool. Building and updating the corpus "
            "need a session of their own; use the address of the PostgreSQL "
            "server itself."
        )
    conn.execute(f"SET search_path TO {validate_schema(schema)}")


class PostgresBackend(Backend):
    name = "postgresql"

    # -- connections --------------------------------------------------------

    def connect(self, target: CorpusTarget, *, readonly: bool = True) -> Any:
        import psycopg
        from psycopg.rows import dict_row

        # Autocommit is load-bearing: a failed probe inside a transaction
        # poisons every later statement in it (InFailedSqlTransaction).
        schema = validate_schema(target.schema)
        conn = psycopg.connect(target.location, row_factory=dict_row, autocommit=True)
        try:
            if readonly:
                conn.read_schema = schema
                conn.prepare_threshold = None  # prepared statements are per session
            else:
                use_schema(conn, schema)
        except BaseException:
            conn.close()
            raise
        return conn

    def execute(self, conn: Any, query: str, params: tuple = ()) -> Any:
        schema = getattr(conn, "read_schema", None)
        if schema is None:  # opened for building
            return conn.execute(query, tuple(params))
        with conn.transaction():
            conn.execute(
                f"SET TRANSACTION READ ONLY; SET LOCAL search_path TO {schema}"
            )
            return conn.execute(query, tuple(params))

    def has_table(self, conn: Any, name: str) -> bool:
        row = self.execute(
            conn,
            "SELECT 1 AS present FROM information_schema.tables "
            "WHERE table_schema = current_schema() AND table_name = %s",
            (name,),
        ).fetchone()
        return row is not None

    def fts_match(self, query: str):
        return (
            "works w",
            "w.search_vector @@ websearch_to_tsquery(%s, %s)",
            (TEXT_SEARCH_CONFIG, query),
        )

    # -- side-by-side builds ------------------------------------------------

    def build_target(self, served: CorpusTarget, name: str) -> CorpusTarget:
        return served.with_schema(build_schema_name(served.schema, name))

    def previous_target(self, served: CorpusTarget) -> CorpusTarget:
        return served.with_schema(f"{served.schema}{PREVIOUS_SUFFIX}")

    def _admin(self, target: CorpusTarget):
        import psycopg
        from psycopg.rows import dict_row

        return psycopg.connect(target.location, row_factory=dict_row, autocommit=True)

    @staticmethod
    def _schemas(conn, prefix: str) -> list[str]:
        rows = conn.execute(
            "SELECT schema_name FROM information_schema.schemata "
            "WHERE schema_name = %s OR schema_name LIKE %s ORDER BY schema_name",
            (prefix, prefix.replace("_", r"\_") + r"\_\_%"),
        ).fetchall()
        return [row["schema_name"] for row in rows]

    def exists(self, target: CorpusTarget) -> bool:
        with self._admin(target) as conn:
            row = conn.execute(
                "SELECT 1 FROM information_schema.schemata WHERE schema_name = %s",
                (target.schema,),
            ).fetchone()
            return row is not None

    def list_slots(self, served: CorpusTarget) -> list[BuildSlot]:
        previous = self.previous_target(served).schema
        slots = []
        with self._admin(served) as conn:
            for schema in self._schemas(conn, served.schema):
                if schema == served.schema:
                    role = "served"
                elif schema == previous:
                    role = "previous"
                elif schema.startswith(served.schema + BUILD_INFIX):
                    role = "build"
                else:
                    continue
                slots.append(BuildSlot(schema, role, served.with_schema(schema)))
        return slots

    def promote(
        self, served: CorpusTarget, build: CorpusTarget, *, drop_previous: bool
    ) -> dict[str, Any]:
        cur = validate_schema(served.schema)
        new = validate_schema(build.schema)
        prev = validate_schema(self.previous_target(served).schema)
        if new == cur:
            raise RuntimeError(f"schema {new} is already the served corpus")
        dropped = None
        with self._admin(served) as conn:
            present = set(self._schemas(conn, cur))
            if new not in present:
                raise RuntimeError(f"no build schema {new} to promote")
            with conn.transaction():
                if prev in present and cur in present:
                    if not drop_previous:
                        raise RuntimeError(
                            f"schema {prev} is still kept for rollback. Promoting "
                            "again would drop it; pass drop_previous=True "
                            "(--drop-previous) to drop it, or drop it yourself."
                        )
                    conn.execute(f"DROP SCHEMA {prev} CASCADE")
                    dropped = prev
                if cur in present:
                    conn.execute(f"ALTER SCHEMA {cur} RENAME TO {prev}")
                conn.execute(f"ALTER SCHEMA {new} RENAME TO {cur}")
        return {
            "served": f"{cur} (was {new})",
            "previous": prev if cur in present else None,
            "dropped": dropped,
        }

    def rollback(self, served: CorpusTarget) -> dict[str, Any]:
        cur = validate_schema(served.schema)
        prev = validate_schema(self.previous_target(served).schema)
        swap = validate_schema(f"{cur}{_SWAP_SUFFIX}")
        with self._admin(served) as conn:
            present = set(self._schemas(conn, cur))
            if prev not in present:
                raise RuntimeError(f"nothing to roll back to: schema {prev} is absent")
            with conn.transaction():
                if cur in present:
                    conn.execute(f"ALTER SCHEMA {cur} RENAME TO {swap}")
                conn.execute(f"ALTER SCHEMA {prev} RENAME TO {cur}")
                if cur in present:
                    conn.execute(f"ALTER SCHEMA {swap} RENAME TO {prev}")
        return {"served": cur, "previous": prev}

    # -- metadata -------------------------------------------------------------

    def write_meta(self, conn: Any, values: dict[str, Any]) -> None:
        conn.execute(
            f"CREATE TABLE IF NOT EXISTS {META_TABLE} "
            "(key TEXT PRIMARY KEY, value TEXT)"
        )
        with conn.cursor() as cur:
            cur.executemany(
                f"INSERT INTO {META_TABLE} (key, value) VALUES (%s, %s) "
                "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
                [(k, str(v)) for k, v in values.items()],
            )
        if not conn.autocommit:
            conn.commit()


# EOF
