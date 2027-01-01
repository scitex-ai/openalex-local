"""Main API for openalex_local.

Supports two modes:
- db: Direct corpus access (requires a reachable, populated corpus)
- http: HTTP API access (requires API server)

Mode is auto-detected or can be set explicitly via:
- OPENALEX_LOCAL_MODE environment variable ("db" or "http")
- OPENALEX_LOCAL_API_URL environment variable (API URL)
- configure() or configure_http() functions

Where the corpus lives is resolved by ``_core.target.resolve_target``
(sqlite by default; postgresql needs an explicit DSN).
"""

from collections.abc import Sequence
from time import perf_counter
from typing import List, Optional

from . import fts
from .config import Config
from .db import close_db, get_db
from .models import SearchResult, Work
from .search_trace import RecordPath, record_search, search_time
from . import titles

__all__ = [
    # Core functions
    "search",
    "search_many",
    "count",
    "find_by_title",
    "get",
    "get_many",
    "exists",
    "info",
    # Enrich functions
    "enrich",
    "enrich_ids",
    # Configuration
    "configure",
    "get_mode",
    # Models (public)
    "Work",
    "SearchResult",
]


def _get_http_client():
    """Get HTTP client (lazy import to avoid circular dependency)."""
    from .._remote import RemoteClient

    return RemoteClient(Config.get_api_url())


def search(
    query: str,
    limit: int = 20,
    offset: int = 0,
    year_from: Optional[int] = None,
    year_to: Optional[int] = None,
    *,
    record_path: RecordPath | None = None,
) -> SearchResult:
    """
    Full-text search across works.

    Uses the corpus full-text index over titles and abstracts.

    Args:
        query: Search query (web-search syntax: bare words, "quoted
            phrases", ``or``, leading ``-`` to exclude)
        limit: Maximum results to return
        offset: Skip first N results (for pagination)
        year_from: Only works published in this year or later
        year_to: Only works published in this year or earlier
        record_path: Optional path for a new JSON record containing the query

    Returns:
        SearchResult with matching works

    Example:
        >>> from openalex_local import search
        >>> results = search("machine learning")
        >>> print(f"Found {results.total} matches")
    """
    years = {"year_from": year_from, "year_to": year_to}
    if Config.get_mode() == "http":
        client = _get_http_client()
        return client.search(
            query=query, limit=limit, offset=offset, record_path=record_path, **years
        )
    searched_at = search_time() if record_path is not None else None
    result = fts.search(query, limit, offset, **years)
    if record_path is not None and searched_at is not None:
        return record_search(result, record_path, searched_at)
    return result


def search_many(
    queries: Sequence[str],
    limit: int = 20,
    offset: int = 0,
    *,
    year_from: int | None = None,
    year_to: int | None = None,
    record_path: RecordPath | None = None,
) -> SearchResult:
    """Search each expression and merge the returned pages by OpenAlex ID.

    Limit and offset apply to each expression. Earlier expressions take
    priority and each page keeps its ordinary search order. The returned
    total counts the distinct works in these pages. Pass record_path to
    write one JSON record containing the expressions and merged IDs.
    """
    if isinstance(queries, str) or not queries or not all(
        isinstance(query, str) and query.strip() for query in queries
    ):
        raise ValueError("queries must be a nonempty sequence of search expressions")

    options = {
        "limit": limit,
        "offset": offset,
        "year_from": year_from,
        "year_to": year_to,
    }
    searched_at = search_time() if record_path is not None else None
    start = perf_counter()
    if Config.get_mode() == "http":
        client = _get_http_client()
        pages = [client.search(query, **options) for query in dict.fromkeys(queries)]
    else:
        db = get_db()
        pages = [fts.search(query, db=db, **options) for query in dict.fromkeys(queries)]

    metadata = pages[0].corpus_metadata()
    if any(page.corpus_metadata() != metadata for page in pages[1:]):
        raise RuntimeError("The corpus changed during the search. Retry the same queries.")

    by_id: dict[str, Work] = {}
    for page in pages:
        for work in page:
            by_id.setdefault(work.openalex_id, work)
    merged = SearchResult(
        works=list(by_id.values()),
        total=len(by_id),
        query=" | ".join(queries),
        elapsed_ms=(perf_counter() - start) * 1000,
        queries=list(queries),
        **metadata,
    )
    if record_path is not None and searched_at is not None:
        return record_search(merged, record_path, searched_at)
    return merged


def count(
    query: str,
    year_from: Optional[int] = None,
    year_to: Optional[int] = None,
) -> int:
    """
    Count matching works without fetching results.

    Args:
        query: Full-text search query
        year_from: Only works published in this year or later
        year_to: Only works published in this year or earlier

    Returns:
        Number of matching works
    """
    if Config.get_mode() == "http":
        client = _get_http_client()
        result = client.search(
            query=query, limit=1, year_from=year_from, year_to=year_to
        )
        return result.total
    return fts.count(query, year_from=year_from, year_to=year_to)


def find_by_title(title: str, limit: int = 10) -> List[Work]:
    """
    Get the works whose whole title is ``title``.

    Upper and lower case and punctuation make no difference. Several works can
    share a title ("Editorial"), so this returns a list.

    Args:
        title: The whole title
        limit: Maximum works to return

    Returns:
        List of works; empty if none has this title

    Example:
        >>> from openalex_local import find_by_title
        >>> works = find_by_title("The Protein Data Bank")
    """
    if Config.get_mode() == "http":
        return _get_http_client().find_by_title(title, limit=limit)
    return titles.find_by_title(title, limit)


def get(id_or_doi: str) -> Optional[Work]:
    """
    Get a work by OpenAlex ID or DOI.

    Args:
        id_or_doi: OpenAlex ID (e.g., W2741809807) or DOI

    Returns:
        Work object or None if not found

    Example:
        >>> from openalex_local import get
        >>> work = get("W2741809807")
        >>> work = get("10.1038/nature12373")
        >>> print(work.title)
    """
    if Config.get_mode() == "http":
        client = _get_http_client()
        return client.get(id_or_doi)

    db = get_db()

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


def get_many(ids: List[str]) -> List[Work]:
    """
    Get multiple works by OpenAlex ID or DOI.

    Args:
        ids: List of OpenAlex IDs or DOIs

    Returns:
        List of Work objects (missing IDs are skipped)
    """
    if Config.get_mode() == "http":
        client = _get_http_client()
        return client.get_many(ids)

    works = []
    for id_or_doi in ids:
        work = get(id_or_doi)
        if work:
            works.append(work)
    return works


def exists(id_or_doi: str) -> bool:
    """
    Check if a work exists in the database.

    Args:
        id_or_doi: OpenAlex ID or DOI

    Returns:
        True if work exists
    """
    if Config.get_mode() == "http":
        client = _get_http_client()
        return client.exists(id_or_doi)

    db = get_db()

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


def configure(dsn: str) -> None:
    """
    Configure for direct corpus access at an explicit address.

    Only needed to reach a corpus OTHER than the configured one (see
    ``OPENALEX_LOCAL_BACKEND`` and ``.scitex/openalex-local/config.yaml``).

    Args:
        dsn: A SQLite file path (sqlite backend) or a PostgreSQL connection
            string (postgresql backend).

    Example:
        >>> from openalex_local import configure
        >>> configure("/data/openalex/openalex.db")
        >>> configure("postgresql://reader@db-host:5432/scitex")
    """
    Config.set_dsn(dsn)
    close_db()


def configure_http(api_url: str = "http://localhost:31292") -> None:
    """
    Configure for HTTP API access.

    Args:
        api_url: URL of OpenAlex Local API server

    Example:
        >>> from openalex_local import configure_http
        >>> configure_http("http://localhost:31292")
    """
    Config.set_api_url(api_url)


def get_mode() -> str:
    """
    Get current mode.

    Returns:
        "db" or "http"
    """
    return Config.get_mode()


def info() -> dict:
    """
    Get database/API information.

    Returns:
        Dictionary with database stats and mode info

    Raises:
        FileNotFoundError: If no database configured and HTTP mode unavailable
    """
    mode = Config.get_mode()

    if mode == "http":
        client = _get_http_client()
        http_info = client.info()
        return {"mode": "http", "status": "ok", **http_info}

    # DB mode - raises if the corpus cannot be opened
    from .status_report import corpus_info

    db = get_db()
    report = corpus_info(db)

    # Sources table is optional (PostgreSQL build step 04)
    sources_count = 0
    has_sources = False
    try:
        if db.has_sources_table():
            has_sources = True
            row = db.fetchone("SELECT COUNT(*) as count FROM sources")
            sources_count = (row["count"] or 0) if row else 0
    except Exception:
        pass  # sources table not built

    return {
        "status": "ok",
        "mode": "db",
        "dsn": report["database"],
        **report,
        "work_count": report["total_works"] or 0,
        "has_sources": has_sources,
        "sources_count": sources_count,
    }


def enrich(
    results: SearchResult,
    include_abstract: bool = True,
    include_concepts: bool = True,
) -> SearchResult:
    """
    Enrich search results with full metadata.

    This function re-fetches works from the database to ensure all fields
    are populated, including abstract and concepts which may be truncated
    in search results.

    Args:
        results: SearchResult from a search query
        include_abstract: Include full abstract text (default True)
        include_concepts: Include concept/topic data (default True)

    Returns:
        SearchResult with enriched Work objects

    Example:
        >>> results = search("machine learning", limit=10)
        >>> enriched = enrich(results)
        >>> for work in enriched:
        ...     print(work.abstract)  # Full abstract available
    """
    if not results.works:
        return results

    # Get full work data for each work
    ids = [w.openalex_id for w in results.works]
    enriched_works = get_many(ids)

    # If concepts/abstract not wanted, clear them
    if not include_abstract:
        for work in enriched_works:
            work.abstract = None
    if not include_concepts:
        for work in enriched_works:
            work.concepts = []
            work.topics = []

    return SearchResult(
        works=enriched_works,
        total=results.total,
        query=results.query,
        elapsed_ms=results.elapsed_ms,
    )


def enrich_ids(
    ids: List[str],
    include_abstract: bool = True,
    include_concepts: bool = True,
) -> List[Work]:
    """
    Enrich a list of OpenAlex IDs or DOIs with full metadata.

    Args:
        ids: List of OpenAlex IDs (e.g., W2741809807) or DOIs
        include_abstract: Include full abstract text (default True)
        include_concepts: Include concept/topic data (default True)

    Returns:
        List of Work objects with full metadata

    Example:
        >>> ids = ["W2741809807", "10.1038/nature12373"]
        >>> works = enrich_ids(ids)
        >>> for work in works:
        ...     print(f"{work.title}: {work.cited_by_count} citations")
    """
    works = get_many(ids)

    if not include_abstract:
        for work in works:
            work.abstract = None
    if not include_concepts:
        for work in works:
            work.concepts = []
            work.topics = []

    return works
