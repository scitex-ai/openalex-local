#!/usr/bin/env python3
# File: src/openalex_local/_build/postgres_connection.py
"""Connect to the served PostgreSQL corpus for an in-place change.

Used by the packaged differential update and re-exported by
``scripts/database/_build_helpers.py`` for the post-build scripts, so both
resolve the same DSN and schema.
"""

from __future__ import annotations

from typing import Optional

__all__ = ["connect", "postgres_target", "resolve_dsn"]


def postgres_target(override: Optional[str] = None):
    """The PostgreSQL corpus for this run (``override`` wins over the config)."""
    from .._core.target import resolve_target

    return resolve_target(backend="postgresql", location=override)


def resolve_dsn(override: Optional[str] = None) -> str:
    """The corpus DSN for this run (``--dsn`` wins over the config)."""
    return postgres_target(override).location


def connect(dsn: Optional[str] = None, *, autocommit: bool = False):
    """Open a connection to the corpus schema.

    ``autocommit=False`` by default because the build steps batch: they insert
    thousands of rows and then commit once. Steps that only run DDL pass
    ``autocommit=True``.
    """
    import psycopg

    from .._core.backends.postgres import use_schema

    target = postgres_target(dsn)
    conn = psycopg.connect(target.location, autocommit=autocommit)
    try:
        use_schema(conn, target.schema)
        if not autocommit:
            conn.commit()
    except BaseException:
        conn.close()
        raise
    return conn


# EOF
