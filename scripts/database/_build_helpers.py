#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# File: scripts/database/_build_helpers.py
"""Shared helpers for the PostgreSQL post-build scripts (04-10).

The parsers live in the package (:mod:`openalex_local._build.parse`) and are
re-exported here, so the package builder (``openalex-local db build``, both
backends) and these scripts parse a record identically.

The optional tables these scripts add (sources, citations, impact factors)
are PostgreSQL-only. ``connect`` resolves the DSN and schema the package
resolves for the ``postgresql`` backend (``OPENALEX_LOCAL_PG_DSN`` /
``OPENALEX_LOCAL_PG_SCHEMA`` / config, else ``scitex_dev.store.host_store``)
and sets ``search_path`` to that schema, so a script writes beside the
``works`` table it reads. Pass ``--dsn`` to override the DSN and set
``OPENALEX_LOCAL_PG_SCHEMA`` to run a step against a staged build schema.
"""

from __future__ import annotations

from typing import Optional

from openalex_local._build.parse import (  # noqa: F401  (re-exported)
    extract_authors,
    extract_concepts,
    extract_topics,
    parse_work,
    reconstruct_abstract,
)

__all__ = [
    "connect",
    "extract_authors",
    "extract_concepts",
    "extract_topics",
    "parse_work",
    "reconstruct_abstract",
    "resolve_dsn",
]


def _pg_target(override: Optional[str] = None):
    from openalex_local._core.target import resolve_target

    return resolve_target(backend="postgresql", location=override)


def resolve_dsn(override: Optional[str] = None) -> str:
    """The corpus DSN for this run (``--dsn`` wins over the config)."""
    return _pg_target(override).location


def connect(dsn: Optional[str] = None, *, autocommit: bool = False):
    """Open a connection to the corpus schema.

    ``autocommit=False`` by default because the build steps batch: they insert
    thousands of rows and then commit once. Steps that only run DDL pass
    ``autocommit=True``.
    """
    import psycopg

    target = _pg_target(dsn)
    conn = psycopg.connect(target.location, autocommit=autocommit)
    conn.execute(f"SET search_path TO {target.schema}")
    if not autocommit:
        conn.commit()
    return conn


# EOF
