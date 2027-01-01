#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# File: src/openalex_local/_core/db.py
"""Open the corpus and run SQL against it — on either storage backend.

The corpus lives in SQLite (the default: one file) or PostgreSQL (one
schema); :mod:`openalex_local._core.target` resolves which, and
:mod:`openalex_local._core.backends` holds everything that differs between
them. This module is written once for both: queries use ``%s`` placeholders
and the backend adapts them.

WHY RECONNECT CHECKS EXIST
--------------------------
A promote swaps the served corpus underneath a running server. PostgreSQL
resolves the schema by name on every statement, so nothing is needed there.
SQLite holds the old FILE open, so :func:`get_db` compares the backend's
``served_identity`` (the symlink's resolved path) with the one the
connection was opened on and reopens when they differ.
"""

from __future__ import annotations

import json as _json
import threading as _threading
from contextlib import contextmanager as _contextmanager
from functools import cached_property as _cached_property
from typing import Any, Dict, Generator, List, Optional

from .backends import Backend as _Backend
from .backends import backend_for as _backend_for
from .config import Config as _Config
from .target import CorpusTarget as _CorpusTarget

__all__ = [
    "Database",
    "get_db",
    "close_db",
    "connection",
    "corpus_available",
]


class Database:
    """One open connection to the corpus.

    Usable directly or as a context manager. Rows come back as ``dict`` on
    both backends.
    """

    def __init__(
        self,
        dsn: Optional[str] = None,
        *,
        target: Optional[_CorpusTarget] = None,
        readonly: bool = True,
    ):
        """Open the corpus.

        Args:
            dsn: A PostgreSQL DSN or a SQLite file path. When None, the
                corpus this process resolves to (see ``_core.target``).
            target: A fully resolved target (wins over ``dsn``).
            readonly: Open for reading only (the default for serving).
        """
        if target is None:
            target = _Config.get_target() if not dsn else _Config.target_for(dsn)
        self.target: _CorpusTarget = target
        self.backend: _Backend = _backend_for(target)
        self.readonly = readonly
        self.identity = self.backend.served_identity(target)
        self.conn = None
        self._connect()

    @property
    def dsn(self) -> str:
        """The corpus location (path or DSN). Kept for 0.8 callers."""
        return self.target.location

    @property
    def backend_name(self) -> str:
        return self.backend.name

    def _connect(self) -> None:
        """Establish the connection."""
        self.conn = self.backend.connect(self.target, readonly=self.readonly)

    def is_stale(self) -> bool:
        """Whether a promote has swapped the served corpus since opening."""
        current = self.backend.served_identity(self.target)
        return current is not None and current != self.identity

    def close(self) -> None:
        """Close the connection."""
        if self.conn:
            self.conn.close()
            self.conn = None

    def __enter__(self) -> "Database":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def execute(self, query: str, params: tuple = ()) -> Any:
        """Execute one ``%s``-placeholder statement and return its cursor."""
        return self.backend.execute(self.conn, query, params)

    def fetchone(self, query: str, params: tuple = ()) -> Optional[Dict[str, Any]]:
        """Execute and fetch one row, or None."""
        cursor = self.execute(query, params)
        return cursor.fetchone()

    def fetchall(self, query: str, params: tuple = ()) -> List[Dict[str, Any]]:
        """Execute and fetch every row."""
        cursor = self.execute(query, params)
        return cursor.fetchall()

    def get_work(self, openalex_id: str) -> Optional[Dict[str, Any]]:
        """
        Get work data by OpenAlex ID.

        Args:
            openalex_id: OpenAlex ID (e.g., W2741809807)

        Returns:
            Work data dictionary or None
        """
        row = self.fetchone(
            "SELECT * FROM works WHERE openalex_id = %s", (openalex_id,)
        )
        if row:
            return self._row_to_dict(row)
        return None

    def get_work_by_doi(self, doi: str) -> Optional[Dict[str, Any]]:
        """
        Get work data by DOI.

        Args:
            doi: DOI string

        Returns:
            Work data dictionary or None
        """
        row = self.fetchone("SELECT * FROM works WHERE doi = %s", (doi,))
        if row:
            return self._row_to_dict(row)
        return None

    def _row_to_dict(self, row: Dict[str, Any]) -> Dict[str, Any]:
        """Copy a row to a plain dict, parsing its JSON-bearing columns.

        The columns are declared ``text`` rather than ``jsonb`` because they
        are written verbatim from the upstream snapshot and never queried
        structurally; decoding them here keeps that decision invisible to
        callers. A column that already arrives decoded (a caller that
        selected it as ``jsonb``) is passed through untouched.
        """
        result = dict(row)
        if "is_oa" in result and result["is_oa"] is not None:
            result["is_oa"] = bool(result["is_oa"])

        for field in ["authors_json", "concepts_json", "topics_json"]:
            if field in result and result[field]:
                result[field.replace("_json", "")] = _loads_or(result[field], [])

        if "raw_json" in result and result["raw_json"]:
            result["raw"] = _loads_or(result["raw_json"], {})

        return result

    def get_source_metrics(self, issn: str) -> Optional[Dict[str, Any]]:
        """
        Get source/journal metrics by ISSN.

        Uses SciTeX Impact Factor (OpenAlex) from precomputed table when available,
        combined with source metrics in a single optimized query.

        Args:
            issn: Journal ISSN

        Returns:
            Dictionary with scitex_if, h_index, cited_by_count or None
        """
        if not issn:
            return None

        # Single optimized query with LEFT JOIN to get both SciTeX IF and source metrics
        row = self.fetchone(
            """
            SELECT
                jif.impact_factor as scitex_if,
                jif.year as if_year,
                s.h_index as source_h_index,
                s.cited_by_count as source_cited_by_count,
                COALESCE(s.display_name, jif.journal_name) as source_name
            FROM issn_lookup l
            JOIN sources s ON l.source_id = s.id
            LEFT JOIN (
                SELECT issn, impact_factor, journal_name, year
                FROM journal_impact_factors
                WHERE issn = %s
                ORDER BY year DESC
                LIMIT 1
            ) jif ON jif.issn = l.issn
            WHERE l.issn = %s
            """,
            (issn, issn),
        )
        if row:
            return dict(row)

        # Fallback: check journal_impact_factors only (journal may not be in sources)
        row = self.fetchone(
            """
            SELECT impact_factor as scitex_if, journal_name as source_name, year as if_year
            FROM journal_impact_factors
            WHERE issn = %s
            ORDER BY year DESC
            LIMIT 1
            """,
            (issn,),
        )
        if row:
            return dict(row)

        # Final fallback: search in sources.issns JSON field
        row = self.fetchone(
            """
            SELECT h_index as source_h_index,
                   cited_by_count as source_cited_by_count,
                   display_name as source_name
            FROM sources
            WHERE issn_l = %s OR issns LIKE %s
            """,
            (issn, f'%"{issn}"%'),
        )
        if row:
            return dict(row)

        return None

    def has_table(self, name: str) -> bool:
        """Whether ``name`` is a table in the served corpus."""
        return self.backend.has_table(self.conn, name)

    def meta(self) -> Dict[str, str]:
        """The corpus's recorded build metadata (``{}`` when none)."""
        return self.backend.read_meta(self.conn)

    @_cached_property
    def legacy_newest_publication_date(self) -> Optional[str]:
        """Read older corpora once per connection when no date was saved."""
        from .state import LATEST_PUBLICATION_SQL

        columns = self.execute("SELECT * FROM works LIMIT 0").description
        if not any(column[0] == "publication_date" for column in columns):
            return None
        return self.fetchone(LATEST_PUBLICATION_SQL)["newest"] or None

    def has_sources_table(self) -> bool:
        """Check if sources table exists."""
        return self.has_table("sources")


def _loads_or(value: Any, fallback: Any) -> Any:
    """Decode ``value`` as JSON, or return ``fallback`` when it will not."""
    if not isinstance(value, (str, bytes, bytearray)):
        return value
    try:
        return _json.loads(value)
    except (TypeError, ValueError):
        return fallback


# Thread-local storage: neither driver's connection is safe to share across
# threads, so each thread opens its own.
_local = _threading.local()


def get_db() -> Database:
    """Get or create the calling thread's corpus connection."""
    db = getattr(_local, "db", None)
    if db is not None and db.is_stale():
        db.close()
        db = None
    if db is None:
        db = _local.db = Database()
    return db


def close_db() -> None:
    """Close the calling thread's corpus connection."""
    if hasattr(_local, "db") and _local.db:
        _local.db.close()
        _local.db = None


def corpus_available() -> bool:
    """Whether the corpus is reachable AND actually holds a ``works`` table.

    Both halves matter: an empty or half-built database must not count as
    present, or every query fails one layer down on a missing table.
    """
    try:
        with Database() as db:
            return db.has_table("works")
    except Exception:
        return False


@_contextmanager
def connection(dsn: Optional[str] = None) -> Generator[Database, None, None]:
    """
    Context manager for a corpus connection.

    Args:
        dsn: PostgreSQL DSN or SQLite path. If None, resolved for this host.

    Yields:
        Database instance
    """
    db = Database(dsn)
    try:
        yield db
    finally:
        db.close()


# EOF
