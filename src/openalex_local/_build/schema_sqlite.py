#!/usr/bin/env python3
# File: src/openalex_local/_build/schema_sqlite.py
"""The SQLite corpus schema — sibling of :mod:`.schema_postgres`.

Same ``works`` columns, in the same order (:data:`WORKS_COLUMNS`), with the
types SQLite has: ``is_oa`` is an INTEGER 0/1 and is converted to a bool when
a row is read. Full-text search is the FTS5 table ``works_fts`` with
external content over ``works`` — the layout 0.7.x built, so files built by
0.7.x and by this module are served by the same code.

The FTS table is filled ONCE, after the load (``'rebuild'``), not by
triggers during it: a served build is read-only, and per-row triggers would
roughly double the cost of loading 460M rows.
"""

from __future__ import annotations

from .schema_postgres import WORKS_COLUMNS

__all__ = [
    "FTS_DDL",
    "FTS_REBUILD",
    "WORKS_COLUMNS",
    "WORKS_DDL",
    "WORKS_INDEXES_DDL",
]

WORKS_DDL = """
CREATE TABLE IF NOT EXISTS works (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    openalex_id TEXT UNIQUE NOT NULL,
    doi TEXT,
    title TEXT,
    abstract TEXT,
    year INTEGER,
    publication_date TEXT,
    type TEXT,
    language TEXT,
    source TEXT,
    source_id TEXT,
    issn TEXT,
    volume TEXT,
    issue TEXT,
    first_page TEXT,
    last_page TEXT,
    publisher TEXT,
    cited_by_count INTEGER DEFAULT 0,
    is_oa INTEGER DEFAULT 0,
    oa_status TEXT,
    oa_url TEXT,
    authors_json TEXT,
    concepts_json TEXT,
    topics_json TEXT,
    referenced_works_json TEXT,
    ref_count INTEGER,
    raw_json TEXT,
    title_hash INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""

WORKS_INDEXES_DDL = """
CREATE INDEX IF NOT EXISTS idx_works_doi ON works(doi);
CREATE INDEX IF NOT EXISTS idx_works_year ON works(year);
CREATE INDEX IF NOT EXISTS idx_works_publication_date ON works(publication_date);
CREATE INDEX IF NOT EXISTS idx_works_source ON works(source);
CREATE INDEX IF NOT EXISTS idx_works_type ON works(type);
CREATE INDEX IF NOT EXISTS idx_works_language ON works(language);
CREATE INDEX IF NOT EXISTS idx_works_cited_by_count ON works(cited_by_count);
CREATE INDEX IF NOT EXISTS idx_works_is_oa ON works(is_oa);
CREATE INDEX IF NOT EXISTS idx_works_title_hash ON works(title_hash, id);
"""

FTS_DDL = """
CREATE VIRTUAL TABLE IF NOT EXISTS works_fts USING fts5(
    openalex_id,
    title,
    abstract,
    content='works',
    content_rowid='id',
    tokenize='porter unicode61'
);
"""

FTS_REBUILD = "INSERT INTO works_fts(works_fts) VALUES('rebuild')"

# EOF
