#!/usr/bin/env python3
# File: src/openalex_local/_core/state.py
"""Build metadata, kept INSIDE each corpus (``_metadata`` key/value table).

0.8.0 moved these counters into a ``scitex_dev.store.Store`` keyed only by
package name. That cannot describe side-by-side builds: a staged release and
the served one each need their own release date and counts, and a promote
must carry them along. So the metadata lives in the corpus it describes —
the same ``_metadata`` table 0.7.x wrote — on both backends.

Recorded keys (written by ``openalex-local db build``):

``release``                 OpenAlex snapshot date (manifest ``date``)
``last_sync_date``          same as ``release``; the 0.7.x/0.8.x name
``manifest_record_count``   records the manifest declares
``records_read``            records parsed from the partitions
``deleted_ids_applied``     works removed by the merged/deleted-ids list
``total_works``             rows in ``works`` after the build
``fts_total_indexed``       rows covered by the full-text index
``build_started`` / ``build_completed``   UTC ISO-8601 timestamps
``backend`` / ``builder_version``
"""

from __future__ import annotations


LATEST_PUBLICATION_SQL = "SELECT MAX(publication_date) AS newest FROM works"


__all__ = ["get_metadata", "read_all", "set_metadata"]


def read_all(db=None) -> dict[str, str]:
    """Every recorded key of the served corpus (or of ``db``)."""
    from .db import Database

    if db is not None:
        return db.meta()
    with Database() as fresh:
        return fresh.meta()


def get_metadata(key: str, *, db=None, node: str | None = None) -> str | None:
    """Read one recorded value, or None. ``node`` is accepted for 0.8 callers."""
    return read_all(db).get(key)


def set_metadata(key: str, value: str, *, db=None, node: str | None = None) -> None:
    """Record one value in the served corpus (or in ``db``).

    Opens a writable connection: the build steps call this, never the server.
    """
    from .db import Database

    if db is not None:
        db.backend.write_meta(db.conn, {key: value})
        return
    with Database(readonly=False) as fresh:
        fresh.backend.write_meta(fresh.conn, {key: value})


# EOF
