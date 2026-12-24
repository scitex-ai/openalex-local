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
``OPENALEX_LOCAL_PG_SCHEMA`` / config; there is no default server)
and sets ``search_path`` to that schema, so a script writes beside the
``works`` table it reads. Pass ``--dsn`` to override the DSN and set
``OPENALEX_LOCAL_PG_SCHEMA`` to run a step against a staged build schema.
"""

from __future__ import annotations

from openalex_local._build.parse import (  # noqa: F401  (re-exported)
    extract_authors,
    extract_concepts,
    extract_topics,
    parse_work,
    reconstruct_abstract,
)
from openalex_local._build.postgres_connection import (  # noqa: F401  (re-exported)
    connect,
    resolve_dsn,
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

# EOF
