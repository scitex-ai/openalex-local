"""Local search records that an active Clew session can trace."""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from .models import SearchResult
from .paths import get_runtime_dir


def search_time() -> str:
    """UTC start time to put in a search record."""
    return datetime.now(timezone.utc).isoformat()


def local_corpus_location(db) -> dict[str, str]:
    """Describe the selected corpus without copying connection credentials."""
    target = db.target
    if target.is_sqlite:
        return {"backend": "sqlite", "path": db.identity}

    from psycopg.conninfo import conninfo_to_dict

    params = conninfo_to_dict(target.location)
    return {
        "backend": "postgresql",
        "schema": target.schema,
        **{
            key: params[key]
            for key in ("host", "hostaddr", "port", "dbname")
            if key in params
        },
    }


def record_search(
    result: SearchResult,
    *,
    corpus: dict[str, str],
    searched_at: str,
    options: dict[str, Any],
) -> SearchResult:
    """Write a private, immutable file for the exact page the caller received."""
    directory = get_runtime_dir() / "searches"
    directory.mkdir(mode=0o700, exist_ok=True)
    record = {
        "database": "OpenAlex",
        "corpus": corpus,
        **result.corpus_metadata(),
        "query": result.query,
        "searched_at": searched_at,
        "options": options,
        "total": result.total,
        "paper_ids": [work.openalex_id for work in result],
    }
    with NamedTemporaryFile(
        dir=directory, mode="w", encoding="utf-8", prefix=".search-", delete=False
    ) as handle:
        pending = Path(handle.name)
        try:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            handle.flush()
            path = pending.with_name(pending.name[1:] + ".json")
            pending.replace(path)
        finally:
            pending.unlink(missing_ok=True)

    result.trace_path = str(path.resolve())

    clew = sys.modules.get("scitex_clew")
    if clew is not None:
        tracker = clew.get_tracker()
        if tracker is not None:
            tracker.record_output(result.trace_path)
    return result
