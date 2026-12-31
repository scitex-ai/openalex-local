#!/usr/bin/env python3
# File: src/openalex_local/_core/backends/base.py
"""The backend contract.

Queries in this package are written once, with ``%s`` placeholders (the
PostgreSQL driver's style). :meth:`Backend.execute` is the single place that
adapts them; the SQLite backend rewrites ``%s`` to ``?``. Every query in the
package passes values as parameters, never inside SQL literals, so the
rewrite has no literal ``%s`` to trip over.

Full-text search is the one query shape that genuinely differs: PostgreSQL
matches a ``tsvector`` column, SQLite joins an FTS5 table. A backend hands
back the FROM/WHERE fragment for a match, and :mod:`.._core.fts` builds the
rest of the statement around it.

Side-by-side builds: a backend also knows how a release is staged beside the
served corpus and swapped in (``promote``) or swapped back (``rollback``).
The served corpus is never written by a build.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from ..target import CorpusTarget

__all__ = ["META_TABLE", "Backend", "BuildSlot"]

#: Build metadata lives INSIDE each corpus, so a staged build carries its own
#: release date and counters and a promote moves them with it. The name is
#: the one 0.7.x used, so a 0.7.x SQLite file reports what it recorded.
META_TABLE = "_metadata"


@dataclass(frozen=True)
class BuildSlot:
    """One corpus a backend can see: served, previous or a staged build."""

    name: str
    role: str  # "served" | "previous" | "build"
    target: CorpusTarget


class Backend(ABC):
    """Engine-specific operations. Stateless; connections are passed in."""

    name: str = ""

    # -- connections --------------------------------------------------------

    @abstractmethod
    def connect(self, target: CorpusTarget, *, readonly: bool = True) -> Any:
        """Open a connection whose rows come back as ``dict``."""

    @abstractmethod
    def execute(self, conn: Any, query: str, params: tuple = ()) -> Any:
        """Run one statement written with ``%s`` placeholders."""

    @abstractmethod
    def has_table(self, conn: Any, name: str) -> bool:
        """Whether ``name`` exists in the served corpus."""

    @abstractmethod
    def fts_match(self, query: str) -> tuple[str, str, tuple]:
        """``(from_sql, where_sql, params)`` matching ``query``.

        ``from_sql`` names the tables (``works`` aliased ``w``), ``where_sql``
        the predicate. ``query`` uses web-search syntax on both backends:
        bare words (all required), ``"quoted phrases"``, ``or`` and a leading
        ``-`` to exclude.
        """

    def served_identity(self, target: CorpusTarget) -> str | None:
        """A token that changes when a promote swaps the served corpus.

        A long-lived connection compares it to decide whether to reopen.
        ``None`` means the backend needs no reopen (PostgreSQL resolves the
        schema by name on every statement).
        """
        return None

    # -- side-by-side builds ------------------------------------------------

    @abstractmethod
    def build_target(self, served: CorpusTarget, name: str) -> CorpusTarget:
        """Where the build called ``name`` is written, beside ``served``."""

    @abstractmethod
    def previous_target(self, served: CorpusTarget) -> CorpusTarget:
        """Where the previously served corpus is kept for rollback."""

    @abstractmethod
    def exists(self, target: CorpusTarget) -> bool:
        """Whether a corpus is present at ``target``."""

    @abstractmethod
    def list_slots(self, served: CorpusTarget) -> list[BuildSlot]:
        """Every corpus beside ``served``: served, previous and builds."""

    @abstractmethod
    def promote(
        self, served: CorpusTarget, build: CorpusTarget, *, drop_previous: bool
    ) -> dict[str, Any]:
        """Serve ``build``; keep the current corpus as previous."""

    @abstractmethod
    def rollback(self, served: CorpusTarget) -> dict[str, Any]:
        """Swap served and previous."""

    # -- metadata -------------------------------------------------------------

    def read_meta(self, conn: Any) -> dict[str, str]:
        """Every recorded key, or ``{}`` when the table is absent."""
        if not self.has_table(conn, META_TABLE):
            return {}
        rows = self.execute(conn, f"SELECT key, value FROM {META_TABLE}").fetchall()
        return {row["key"]: row["value"] for row in rows}

    @abstractmethod
    def write_meta(self, conn: Any, values: dict[str, Any]) -> None:
        """Upsert ``values`` into the metadata table (created if absent)."""


# EOF
