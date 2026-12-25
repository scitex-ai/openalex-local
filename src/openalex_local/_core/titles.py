#!/usr/bin/env python3
# File: src/openalex_local/_core/titles.py
"""Works by their exact title.

A corpus built with ``works.title_hash`` answers from an index. In an older
one, the words of the title are searched and the hits compared; there, a work
is missed when more than ``_CANDIDATES`` works contain the title.
"""

from __future__ import annotations

from .db import Database, get_db
from .models import Work
from .title_key import TITLE_HASH_VERSION, title_hash, title_key

__all__ = ["find_by_title", "has_title_hashes"]

_CANDIDATES = 1000


def has_title_hashes(db: Database) -> bool:
    """Whether every work of this corpus has a hash this code can compare."""
    return db.meta().get("title_hash_version") == TITLE_HASH_VERSION


def find_by_title(
    title: str, limit: int = 10, db: Database | None = None
) -> list[Work]:
    """Works whose whole title is ``title``, in the order of ``works.id``."""
    key = title_key(title)
    if not key:
        return []
    db = db if db is not None else get_db()
    if has_title_hashes(db):
        rows = db.fetchall(
            "SELECT w.* FROM works w WHERE w.title_hash = %s ORDER BY w.id LIMIT %s",
            (title_hash(title), limit),
        )
    else:
        source, where, params = db.backend.fts_match(f'"{key}"')
        # No ORDER BY: it would read every match before the limit applies.
        rows = db.fetchall(
            f"SELECT w.* FROM {source} WHERE {where} LIMIT %s",
            params + (_CANDIDATES,),
        )
        rows = sorted(rows, key=lambda row: row["id"])
    # Compared again: two titles can share a hash, and a hit need not be a title.
    same = [row for row in rows if title_key(row["title"]) == key]
    return [Work.from_db_row(db._row_to_dict(row)) for row in same[:limit]]


# EOF
