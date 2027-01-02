"""Async API for openalex_local.

Provides async versions of all core API functions using thread-local
database connections and asyncio.to_thread() for non-blocking execution.

Example:
    >>> import asyncio
    >>> from openalex_local import aio
    >>>
    >>> async def main():
    ...     results = await aio.search("machine learning", limit=10)
    ...     work = await aio.get("W2741809807")
    ...     print(f"Found {results.total} matches")
    >>>
    >>> asyncio.run(main())
"""

import asyncio
from typing import Dict, List, Optional

from ._core.api import search_many as _search_many_merged
from ._core.db import get_db as _get_thread_db
from ._core.fts import _count_with_db, _search_with_db
from ._core.models import SearchResult, Work
from ._core.search_trace import RecordPath, record_search, search_time

__all__ = [
    "count",
    "count_many",
    "exists",
    "get",
    "get_many",
    "info",
    "search",
    "search_many",
]


def _search_sync(query: str, limit: int, offset: int, **years) -> SearchResult:
    """Synchronous search with thread-local database."""
    db = _get_thread_db()
    return _search_with_db(db, query, limit, offset, **years)


def _count_sync(query: str, **years) -> int:
    """Synchronous count with thread-local database."""
    db = _get_thread_db()
    return _count_with_db(db, query, **years)


def _get_sync(id_or_doi: str) -> Work | None:
    """Synchronous get with thread-local database."""
    db = _get_thread_db()

    # Try as OpenAlex ID first
    if id_or_doi.startswith("W") or id_or_doi.startswith("w"):
        data = db.get_work(id_or_doi.upper())
        if data:
            return Work.from_db_row(data)

    # Try as DOI
    data = db.get_work_by_doi(id_or_doi)
    if data:
        return Work.from_db_row(data)

    return None


def _get_many_sync(ids: list[str]) -> list[Work]:
    """Synchronous get_many with thread-local database."""
    works = []
    for id_or_doi in ids:
        work = _get_sync(id_or_doi)
        if work:
            works.append(work)
    return works


def _exists_sync(id_or_doi: str) -> bool:
    """Synchronous exists check with thread-local database."""
    db = _get_thread_db()

    # Try as OpenAlex ID first
    if id_or_doi.startswith("W") or id_or_doi.startswith("w"):
        row = db.fetchone(
            "SELECT 1 FROM works WHERE openalex_id = %s", (id_or_doi.upper(),)
        )
        if row:
            return True

    # Try as DOI
    row = db.fetchone("SELECT 1 FROM works WHERE doi = %s", (id_or_doi,))
    return row is not None


def _info_sync() -> dict:
    """Synchronous info with thread-local database."""
    from ._core.status_report import corpus_info

    db = _get_thread_db()
    report = corpus_info(db)
    return {
        "status": "ok",
        "mode": "db",
        "dsn": report["database"],
        **report,
        "work_count": report["total_works"] or 0,
    }


async def search(
    query: str,
    limit: int = 20,
    offset: int = 0,
    year_from: int | None = None,
    year_to: int | None = None,
    *,
    record_path: RecordPath | None = None,
) -> SearchResult:
    """
    Async full-text search across works.

    Args:
        query: Search query (web-search syntax)
        limit: Maximum results to return
        offset: Skip first N results (for pagination)
        year_from: Only works published in this year or later
        year_to: Only works published in this year or earlier
        record_path: Optional path for a new JSON record containing the query

    Returns:
        SearchResult with matching works

    Example:
        >>> results = await aio.search("machine learning", limit=10)
        >>> print(f"Found {results.total} matches")
    """
    searched_at = search_time() if record_path is not None else None
    result = await asyncio.to_thread(
        _search_sync, query, limit, offset, year_from=year_from, year_to=year_to
    )
    if record_path is not None and searched_at is not None:
        return await asyncio.to_thread(record_search, result, record_path, searched_at)
    return result


async def count(
    query: str,
    year_from: int | None = None,
    year_to: int | None = None,
) -> int:
    """
    Async count of matching works.

    Args:
        query: Full-text search query
        year_from: Only works published in this year or later
        year_to: Only works published in this year or earlier

    Returns:
        Number of matching works
    """
    return await asyncio.to_thread(
        _count_sync, query, year_from=year_from, year_to=year_to
    )


async def get(id_or_doi: str) -> Work | None:
    """
    Async get work by OpenAlex ID or DOI.

    Args:
        id_or_doi: OpenAlex ID (e.g., W2741809807) or DOI

    Returns:
        Work object or None if not found

    Example:
        >>> work = await aio.get("W2741809807")
        >>> work = await aio.get("10.1038/nature12373")
    """
    return await asyncio.to_thread(_get_sync, id_or_doi)


async def get_many(ids: list[str]) -> list[Work]:
    """
    Async get multiple works by OpenAlex ID or DOI.

    Args:
        ids: List of OpenAlex IDs or DOIs

    Returns:
        List of Work objects (missing IDs are skipped)
    """
    return await asyncio.to_thread(_get_many_sync, ids)


async def exists(id_or_doi: str) -> bool:
    """
    Async check if a work exists in the database.

    Args:
        id_or_doi: OpenAlex ID or DOI

    Returns:
        True if work exists
    """
    return await asyncio.to_thread(_exists_sync, id_or_doi)


async def info() -> dict:
    """
    Async get database information.

    Returns:
        Dictionary with database stats
    """
    return await asyncio.to_thread(_info_sync)


async def search_many(
    queries: list[str],
    limit: int = 10,
    *,
    merge: bool = False,
    record_path: RecordPath | None = None,
) -> list[SearchResult] | SearchResult:
    """
    Execute multiple searches, optionally merging the pages by OpenAlex ID.

    Args:
        queries: List of search queries
        limit: Maximum results per query
        merge: Return one page of distinct works in query order
        record_path: Optional path for a new JSON record, requires merge=True

    Returns:
        A list of per-query results, or one SearchResult with merge=True

    Example:
        >>> queries = ["machine learning", "neural networks", "deep learning"]
        >>> results = await aio.search_many(queries, limit=5)
        >>> for r in results:
        ...     print(f"{r.query}: {r.total} matches")
    """
    if merge:
        return await asyncio.to_thread(
            _search_many_merged, queries, limit, record_path=record_path
        )
    if record_path is not None:
        raise ValueError("record_path requires merge=True")
    tasks = [search(q, limit=limit) for q in queries]
    return await asyncio.gather(*tasks)


async def count_many(queries: list[str]) -> dict[str, int]:
    """
    Count matches for multiple queries concurrently.

    Args:
        queries: List of search queries

    Returns:
        Dictionary mapping queries to counts

    Example:
        >>> queries = ["machine learning", "neural networks"]
        >>> counts = await aio.count_many(queries)
        >>> print(counts)
        {'machine learning': 5000, 'neural networks': 3000}
    """
    tasks = [count(q) for q in queries]
    counts = await asyncio.gather(*tasks)
    return dict(zip(queries, counts))
