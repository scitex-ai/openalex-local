#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# File: src/openalex_local/_core/fts.py
"""Full-text search over the corpus, on either backend.

One grammar on both: web-search syntax — bare words (all required),
``"quoted phrases"``, ``or``, and a leading ``-`` to exclude. PostgreSQL
parses it with ``websearch_to_tsquery`` against ``works.search_vector``;
SQLite translates it to an FTS5 expression over ``works_fts``
(:func:`openalex_local._core.backends.sqlite.websearch_to_fts5`). Neither
raises on malformed input.

Known difference: PostgreSQL's ``english`` configuration drops stop words
("the", "of"), FTS5 does not, so a query made only of stop words matches
nothing on PostgreSQL and literally on SQLite. Content-word queries return
the same works on both (pinned by the parity tests).

Works whose whole title is the query come first, where the corpus has title
hashes. The others are ordered by ``works.id`` — LIMIT/OFFSET without an ORDER BY may
repeat or skip rows across pages.
"""

import time as _time
from typing import List, Optional

from .db import Database, get_db
from .models import SearchResult, Work
from .search_trace import local_corpus_location, record_search, search_time
from .status_report import search_corpus_metadata
from .title_key import title_hash, title_key
from .titles import has_title_hashes

__all__ = [
    "search",
    "count",
    "search_ids",
]

from .backends.postgres import TEXT_SEARCH_CONFIG  # noqa: E402,F401 (re-export)

#: At most this many works with exactly the searched title are listed first.
_TITLES_FIRST = 100


def _match(db: Database, query: str, year_from, year_to) -> "tuple[str, str, tuple]":
    """``(from_sql, where_sql, params)`` for ``query`` within the years.

    A work without a year is in no range of years.
    """
    source, where, params = db.backend.fts_match(query)
    for operator, year in ((">=", year_from), ("<=", year_to)):
        if year is not None:
            where += f" AND w.year {operator} %s"
            params += (int(year),)
    return source, where, params


def _same_title(db: Database, query: str, source: str, where: str, params: tuple):
    """The matches whose whole title is ``query``, at most ``_TITLES_FIRST``."""
    wanted = title_hash(query)
    if wanted is None or not has_title_hashes(db):
        return []
    rows = db.fetchall(
        f"SELECT w.* FROM {source} WHERE {where} AND w.title_hash = %s "
        "ORDER BY w.id LIMIT %s",
        params + (wanted, _TITLES_FIRST),
    )
    return [row for row in rows if title_key(row["title"]) == title_key(query)]


def search(
    query: str,
    limit: int = 20,
    offset: int = 0,
    db: Optional[Database] = None,
    year_from: Optional[int] = None,
    year_to: Optional[int] = None,
) -> SearchResult:
    """
    Full-text search across works.

    Args:
        query: Search query. Web-search syntax: bare words, "quoted
            phrases", ``or``, and a leading ``-`` to exclude.
        limit: Maximum results to return
        offset: Skip first N results (for pagination)
        db: Database connection (uses singleton if not provided)
        year_from: Only works published in this year or later
        year_to: Only works published in this year or earlier

    Returns:
        SearchResult with matching works

    Example:
        >>> results = search("machine learning neural networks")
        >>> print(f"Found {results.total} matches in {results.elapsed_ms:.1f}ms")
    """
    if db is None:
        db = get_db()

    searched_at = search_time()
    start = _time.perf_counter()

    source, where, params = _match(db, query, year_from, year_to)
    count_row = db.fetchone(
        f"SELECT COUNT(*) AS total FROM {source} WHERE {where}", params
    )
    total = count_row["total"] if count_row else 0

    first = _same_title(db, query, source, where, params) if total else []
    rows = first[offset : offset + limit]
    if first:
        where += f" AND w.id NOT IN ({', '.join(['%s'] * len(first))})"
        params += tuple(row["id"] for row in first)
    if total and len(rows) < limit:
        rows += db.fetchall(
            f"SELECT w.* FROM {source} WHERE {where} ORDER BY w.id LIMIT %s OFFSET %s",
            params + (limit - len(rows), max(0, offset - len(first))),
        )

    elapsed_ms = (_time.perf_counter() - start) * 1000

    # Convert to Work objects
    works = []
    for row in rows:
        data = db._row_to_dict(row)
        works.append(Work.from_db_row(data))

    metadata = db.meta()
    if "newest_publication_date" not in metadata:
        metadata["newest_publication_date"] = db.legacy_newest_publication_date or ""

    result = SearchResult(
        works=works,
        total=total,
        query=query,
        elapsed_ms=elapsed_ms,
        **search_corpus_metadata(metadata),
    )
    return record_search(
        result,
        corpus=local_corpus_location(db),
        searched_at=searched_at,
        options={
            "limit": limit,
            "offset": offset,
            "year_from": year_from,
            "year_to": year_to,
        },
    )


def count(
    query: str,
    db: Optional[Database] = None,
    year_from: Optional[int] = None,
    year_to: Optional[int] = None,
) -> int:
    """
    Count matching works without fetching results.

    Args:
        query: Search query
        db: Database connection
        year_from: Only works published in this year or later
        year_to: Only works published in this year or earlier

    Returns:
        Number of matching works
    """
    if db is None:
        db = get_db()

    source, where, params = _match(db, query, year_from, year_to)
    row = db.fetchone(f"SELECT COUNT(*) AS total FROM {source} WHERE {where}", params)
    return row["total"] if row else 0


def search_ids(
    query: str,
    limit: int = 1000,
    db: Optional[Database] = None,
) -> List[str]:
    """
    Search and return only OpenAlex IDs (faster than full search).

    Args:
        query: Search query
        limit: Maximum IDs to return
        db: Database connection

    Returns:
        List of matching OpenAlex IDs
    """
    if db is None:
        db = get_db()

    source, where, params = db.backend.fts_match(query)
    rows = db.fetchall(
        f"SELECT w.openalex_id FROM {source} WHERE {where} ORDER BY w.id LIMIT %s",
        params + (limit,),
    )

    return [row["openalex_id"] for row in rows]


def _search_with_db(
    db: Database, query: str, limit: int, offset: int, **years
) -> SearchResult:
    """Search with explicit database connection (for thread-safe async)."""
    return search(query, limit, offset, db=db, **years)


def _count_with_db(db: Database, query: str, **years) -> int:
    """Count with explicit database connection (for thread-safe async)."""
    return count(query, db=db, **years)


# EOF
