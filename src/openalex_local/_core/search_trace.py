"""Opt-in search records that an active Clew session can trace."""

import json
import sys
from datetime import datetime, timezone
from os import PathLike
from pathlib import Path
from tempfile import NamedTemporaryFile

from .models import SearchResult

RecordPath = str | PathLike[str]


def search_time() -> str:
    """UTC start time to put in a search record."""
    return datetime.now(timezone.utc).isoformat()


def record_search(
    result: SearchResult, path: RecordPath, searched_at: str
) -> SearchResult:
    """Write one private record without overwriting an existing file."""
    path = Path(path)
    record = {
        "database": "OpenAlex",
        "database_version": result.database_version,
        "last_sync_date": result.last_sync_date,
        "queries": result.queries or [result.query],
        "searched_at": searched_at,
        "paper_ids": [work.openalex_id for work in result],
    }
    with NamedTemporaryFile(
        dir=path.parent, mode="w", encoding="utf-8", prefix=".search-", delete=False
    ) as handle:
        pending = Path(handle.name)
        try:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            handle.flush()
            path.hardlink_to(pending)
        finally:
            pending.unlink(missing_ok=True)

    result.trace_path = str(path.resolve())

    clew = sys.modules.get("scitex_clew")
    if clew is not None:
        tracker = clew.get_tracker()
        if tracker is not None:
            tracker.record_output(result.trace_path)
    return result
