#!/usr/bin/env python3
# File: src/openalex_local/_build/releases.py
"""List, promote and roll back side-by-side builds — either backend.

``promote(name)`` makes a COMPLETED build the served corpus and keeps the
one it replaces as *previous*; ``rollback()`` swaps served and previous back.
Both are a single atomic switch: a symlink ``os.replace`` (SQLite) or schema
renames in one transaction (PostgreSQL). Readers never see a missing corpus.

Only one previous corpus is kept. A second promote would have to discard it,
so it refuses unless ``drop_previous=True`` says so explicitly.
"""

from __future__ import annotations

from typing import Any

from .._core.backends import backend_for
from .._core.config import Config
from .._core.db import Database
from .._core.target import CorpusTarget

__all__ = ["list_builds", "promote", "rollback"]


def _meta(target: CorpusTarget) -> dict[str, str]:
    try:
        with Database(target=target) as db:
            return db.meta()
    except Exception:
        return {}


def list_builds(target: CorpusTarget | None = None) -> list[dict[str, Any]]:
    """Served, previous and staged builds beside the served corpus."""
    served = target or Config.get_target()
    rows = []
    for slot in backend_for(served).list_slots(served):
        meta = _meta(slot.target)
        rows.append(
            {
                "name": slot.name,
                "role": slot.role,
                "location": slot.target.display(),
                "release": meta.get("release"),
                "complete": bool(meta.get("build_completed")),
                "build_completed": meta.get("build_completed"),
                "total_works": meta.get("total_works"),
            }
        )
    return rows


def promote(
    name: str,
    *,
    target: CorpusTarget | None = None,
    drop_previous: bool = False,
) -> dict[str, Any]:
    """Serve the completed build ``name``; keep the current one for rollback.

    Raises:
        RuntimeError: the build is absent or incomplete, or a previous corpus
            exists and ``drop_previous`` is False.
    """
    served = target or Config.get_target()
    backend = backend_for(served)
    build = backend.build_target(served, name)
    if not backend.exists(build):
        raise RuntimeError(f"no build named {name!r} at {build.display()}")
    meta = _meta(build)
    if not meta.get("build_completed"):
        raise RuntimeError(
            f"build {name!r} at {build.display()} is not complete; "
            "finish `openalex-local db build` before promoting it."
        )
    result = backend.promote(served, build, drop_previous=drop_previous)
    return {"backend": served.backend, "release": meta.get("release"), **result}


def rollback(target: CorpusTarget | None = None) -> dict[str, Any]:
    """Serve the previous corpus again (the current one becomes previous)."""
    served = target or Config.get_target()
    result = backend_for(served).rollback(served)
    return {
        "backend": served.backend,
        "release": _meta(served).get("release"),
        **result,
    }


# EOF
