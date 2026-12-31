#!/usr/bin/env python3
# File: src/openalex_local/_core/backends/sqlite.py
"""SQLite backend: the corpus is one file.

LAYOUT OF SIDE-BY-SIDE BUILDS
-----------------------------
With the served path configured as ``<dir>/openalex.db``::

    <dir>/openalex.db            -> releases/2026-10-14/openalex.db   (symlink)
    <dir>/openalex.db.previous   -> releases/2026-07-08/openalex.db   (symlink)
    <dir>/releases/<name>/openalex.db                                  (builds)

A build writes only under ``releases/<name>/``. ``promote`` replaces the
served symlink with ``os.replace`` (an atomic rename), so a reader sees the
old file or the new one and never a missing one. Symlinks are RELATIVE so the
directory can be bind-mounted into a container at another path.

A served path that is still a regular file (the 0.7.x layout) is adopted on
the first promote: it is hard-linked to ``releases/_adopted-<stamp>/`` — no
data is copied — and the name is then swapped to a symlink atomically.

Full-text search uses the ``works_fts`` FTS5 table (external content over
``works``, ``porter unicode61``), the same layout 0.7.x built, so a 0.7.x
file is served unchanged.
"""

from __future__ import annotations

import os
import re
import sqlite3
import time
from pathlib import Path
from typing import Any

from ..target import CorpusTarget
from .base import META_TABLE, Backend, BuildSlot

__all__ = ["SQLiteBackend", "websearch_to_fts5"]

PREVIOUS_SUFFIX = ".previous"
RELEASES_DIR = "releases"

_TOKEN = re.compile(r'-?"[^"]*"?|\S+')


def _quote(term: str) -> str:
    return '"' + term.replace('"', '""') + '"'


def websearch_to_fts5(query: str) -> str | None:
    """Translate web-search syntax into an FTS5 MATCH expression.

    The same grammar PostgreSQL's ``websearch_to_tsquery`` accepts: bare
    words are all required, ``"quoted phrases"`` match in order, ``or``
    between two terms makes either suffice, and a leading ``-`` excludes.
    Every term is emitted quoted, so punctuation in user input can never
    become FTS5 syntax (an unquoted ``-`` or ``:`` is a syntax error there).

    Returns None when nothing positive is left to match (empty input, or
    only exclusions), which the caller turns into "no rows".
    """
    positives: list[str] = []
    negatives: list[str] = []
    pending_or = False
    for raw in _TOKEN.findall(query or ""):
        negate = raw.startswith("-") and len(raw) > 1
        token = raw[1:] if negate else raw
        if token.lower() == "or" and not negate:
            pending_or = bool(positives)
            continue
        text = token.strip('"').strip()
        if not text:
            continue
        term = _quote(text)
        if negate:
            negatives.append(term)
        elif pending_or and positives:
            positives[-1] = f"{positives[-1]} OR {term}"
        else:
            positives.append(term)
        pending_or = False
    if not positives:
        return None
    groups = [f"({p})" if " OR " in p else p for p in positives]
    expr = " AND ".join(groups)
    if negatives:
        expr = f"({expr})" + "".join(f" NOT {n}" for n in negatives)
    return expr


def _dict_row(cursor: sqlite3.Cursor, row: tuple) -> dict[str, Any]:
    return {col[0]: row[idx] for idx, col in enumerate(cursor.description)}


def _relative_link(link: Path, dest: Path) -> None:
    """Point ``link`` at ``dest`` atomically, with a relative target."""
    tmp = link.with_name(f".{link.name}.tmp-{os.getpid()}")
    if tmp.is_symlink() or tmp.exists():
        tmp.unlink()
    os.symlink(os.path.relpath(dest, link.parent), tmp)
    os.replace(tmp, link)


class SQLiteBackend(Backend):
    name = "sqlite"

    # -- connections --------------------------------------------------------

    def connect(self, target: CorpusTarget, *, readonly: bool = True) -> Any:
        path = Path(target.location)
        if readonly:
            if not path.exists():
                raise FileNotFoundError(
                    f"no SQLite corpus at {path}. Build one with "
                    "`openalex-local db build` and `openalex-local db promote`, "
                    "or point OPENALEX_LOCAL_SQLITE_PATH at an existing file."
                )
            uri = f"file:{path.resolve()}?mode=ro"
            conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(path), check_same_thread=False)
        conn.row_factory = _dict_row
        return conn

    def execute(self, conn: Any, query: str, params: tuple = ()) -> Any:
        return conn.execute(query.replace("%s", "?"), tuple(params))

    def has_table(self, conn: Any, name: str) -> bool:
        row = self.execute(
            conn,
            "SELECT 1 AS present FROM sqlite_master "
            "WHERE type IN ('table', 'view') AND name = %s",
            (name,),
        ).fetchone()
        return row is not None

    def fts_match(self, query: str) -> tuple[str, str, tuple]:
        expr = websearch_to_fts5(query)
        if expr is None:
            return "works w", "0 = 1", ()
        return (
            "works_fts f JOIN works w ON w.id = f.rowid",
            "works_fts MATCH %s",
            (expr,),
        )

    def served_identity(self, target: CorpusTarget) -> str | None:
        return os.path.realpath(target.location)

    # -- side-by-side builds ------------------------------------------------

    def build_target(self, served: CorpusTarget, name: str) -> CorpusTarget:
        if name in {"", ".", ".."} or Path(name).name != name:
            raise ValueError("SQLite build name must be a single directory name")
        path = Path(served.location)
        return served.with_location(path.parent / RELEASES_DIR / name / path.name)

    def previous_target(self, served: CorpusTarget) -> CorpusTarget:
        path = Path(served.location)
        return served.with_location(path.with_name(path.name + PREVIOUS_SUFFIX))

    def exists(self, target: CorpusTarget) -> bool:
        return Path(target.location).exists()

    def list_slots(self, served: CorpusTarget) -> list[BuildSlot]:
        path = Path(served.location)
        slots = []
        if path.exists():
            slots.append(BuildSlot(path.name, "served", served))
        previous = self.previous_target(served)
        if Path(previous.location).exists():
            slots.append(BuildSlot(Path(previous.location).name, "previous", previous))
        releases = path.parent / RELEASES_DIR
        if releases.is_dir():
            for entry in sorted(releases.iterdir()):
                candidate = entry / path.name
                if candidate.is_file():
                    slots.append(
                        BuildSlot(entry.name, "build", served.with_location(candidate))
                    )
        return slots

    def _adopt_regular_file(self, path: Path) -> Path:
        """Hard-link a served regular file under releases/ (no data copied)."""
        wal = path.with_name(path.name + "-wal")
        if wal.exists() and wal.stat().st_size > 0:
            raise RuntimeError(
                f"{wal} is not empty; checkpoint the served database "
                "(PRAGMA wal_checkpoint(TRUNCATE)) before promoting."
            )
        stamp = time.strftime("%Y%m%dT%H%M%S", time.gmtime(path.stat().st_mtime))
        adopted = path.parent / RELEASES_DIR / f"_adopted-{stamp}" / path.name
        adopted.parent.mkdir(parents=True, exist_ok=True)
        if not adopted.exists():
            os.link(path, adopted)
        return adopted

    def promote(
        self, served: CorpusTarget, build: CorpusTarget, *, drop_previous: bool
    ) -> dict[str, Any]:
        path = Path(served.location)
        new = Path(build.location).resolve()
        prev_link = Path(self.previous_target(served).location)
        current: Path | None = None
        if path.is_symlink():
            current = path.resolve()
        elif path.exists():
            current = self._adopt_regular_file(path)
        if current is not None and current == new:
            raise RuntimeError(f"{new} is already the served corpus")

        dropped = None
        if prev_link.exists() and current is not None:
            old_prev = prev_link.resolve()
            if not drop_previous:
                raise RuntimeError(
                    f"a previous corpus is still kept for rollback ({old_prev}). "
                    "Promoting again would drop it; pass drop_previous=True "
                    "(--drop-previous) to delete it, or remove it yourself."
                )
            if old_prev not in (new, current):
                old_prev.unlink()
                dropped = str(old_prev)

        if current is not None:
            _relative_link(prev_link, current)
        _relative_link(path, new)
        return {
            "served": str(new),
            "previous": str(current) if current else None,
            "dropped": dropped,
        }

    def rollback(self, served: CorpusTarget) -> dict[str, Any]:
        path = Path(served.location)
        prev_link = Path(self.previous_target(served).location)
        if not prev_link.exists():
            raise RuntimeError(f"nothing to roll back to: {prev_link} does not exist")
        current = path.resolve()
        previous = prev_link.resolve()
        _relative_link(path, previous)
        _relative_link(prev_link, current)
        return {"served": str(previous), "previous": str(current)}

    # -- metadata -------------------------------------------------------------

    def write_meta(self, conn: Any, values: dict[str, Any]) -> None:
        conn.execute(
            f"CREATE TABLE IF NOT EXISTS {META_TABLE} "
            "(key TEXT PRIMARY KEY, value TEXT)"
        )
        conn.executemany(
            f"INSERT INTO {META_TABLE} (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            [(k, str(v)) for k, v in values.items()],
        )
        conn.commit()


# EOF
