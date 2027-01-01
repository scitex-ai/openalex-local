#!/usr/bin/env python3
# File: src/openalex_local/_core/status_report.py
"""What ``/info``, ``/health`` and ``info()`` report — written once.

Counts come from the corpus's own ``_metadata`` (recorded at build time),
never from ``COUNT(*)``: a scan of 460M rows is not something an HTTP status
endpoint may trigger. A corpus without recorded counts (an old or
hand-made one) reports them as ``None`` rather than a guessed number.
"""

from __future__ import annotations

from typing import Any

__all__ = ["corpus_health", "corpus_info"]


def _as_int(value: str | None) -> int | None:
    try:
        return int(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def search_corpus_metadata(meta: dict[str, str]) -> dict[str, str | None]:
    """Freshness recorded by the corpus, including when a search has no hits."""
    version = meta.get("release") or meta.get("snapshot_release")
    return {
        "database_version": version,
        "last_sync_date": meta.get("last_sync_date") or version,
        "newest_publication_date": meta.get("newest_publication_date") or None,
    }


def corpus_info(db) -> dict[str, Any]:
    """Freshness and size of the corpus ``db`` is connected to."""
    meta = db.meta()
    release = meta.get("release") or meta.get("snapshot_release")
    return {
        "backend": db.backend_name,
        "database": db.target.display(),
        "release": release,
        "last_sync_date": meta.get("last_sync_date") or release,
        "newest_publication_date": meta.get("newest_publication_date") or None,
        "build_completed": meta.get("build_completed"),
        "total_works": _as_int(meta.get("total_works")),
        "fts_indexed": _as_int(meta.get("fts_total_indexed")),
        "deleted_ids_applied": _as_int(meta.get("deleted_ids_applied")),
        "manifest_record_count": _as_int(meta.get("manifest_record_count")),
    }


def corpus_health(db) -> dict[str, Any]:
    """Liveness: can the corpus answer a query right now?"""
    has_works = db.has_table("works")
    if has_works:
        db.fetchone("SELECT 1 AS ok FROM works LIMIT 1")
    return {
        "status": "healthy" if has_works else "unhealthy",
        "backend": db.backend_name,
        "database": db.target.display(),
        "database_connected": True,
        "works_table": has_works,
    }


# EOF
