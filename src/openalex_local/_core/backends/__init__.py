#!/usr/bin/env python3
# File: src/openalex_local/_core/backends/__init__.py
"""Storage backends for the corpus: SQLite (default) and PostgreSQL.

A backend owns everything that differs between the two engines and nothing
else: how to connect, the placeholder style, how a full-text query is
matched, how a table is probed, and where side-by-side builds live and how
one is promoted. Lookup, search and ``/info`` are written once on top of it
(see :mod:`openalex_local._core.db` and :mod:`openalex_local._core.fts`).
"""

from __future__ import annotations

from ..target import POSTGRESQL, SQLITE, CorpusTarget
from .base import Backend

__all__ = ["Backend", "backend_for"]


def backend_for(target: CorpusTarget) -> Backend:
    """The backend implementation for ``target``."""
    if target.backend == SQLITE:
        from .sqlite import SQLiteBackend

        return SQLiteBackend()
    if target.backend == POSTGRESQL:
        from .postgres import PostgresBackend

        return PostgresBackend()
    raise ValueError(f"unknown corpus backend {target.backend!r}")


# EOF
