#!/usr/bin/env python3
# File: src/openalex_local/_build/loader.py
"""Build one OpenAlex release into a NEW corpus beside the served one.

    build_release(snapshot_dir)         # release date from manifest.json

1. resolve the build location from the served target and the build name
   (default: the release date) — a new file / a new schema, never the
   served corpus;
2. check the local snapshot against its manifest (every file present at
   its declared size) so a half-finished download cannot become a release;
3. load every partition, oldest first, upserting on ``openalex_id``;
4. delete the works OpenAlex lists in ``deleted_ids.csv.gz`` (merged or
   withdrawn ids), which 0.7.x ignored;
5. build the indexes and the full-text index, count, and record the release
   date, counts and timestamps in the build's own ``_metadata``.

Serving it is a separate, explicit step: :func:`..releases.promote`.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .._core.backends import backend_for
from .._core.config import Config
from .._core.target import CorpusTarget
from .._core.title_key import TITLE_HASH_VERSION
from .parse import parse_work
from .._core.state import LATEST_PUBLICATION_SQL
from .snapshot import (
    S3_WORKS_URL,
    iter_deleted_ids,
    iter_records,
    list_partitions,
    read_manifest,
)
from .writers import open_writer

__all__ = ["build_release", "plan_build", "verify_snapshot"]

Progress = Callable[[str], None]


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _version() -> str:
    try:
        from .. import __version__

        return str(__version__)
    except Exception:  # pragma: no cover - partial install
        return "unknown"


def verify_snapshot(snapshot_dir: Path) -> list[str]:
    """Problems with the local copy, measured against ``manifest.json``.

    Size is the only check the manifest allows (it carries no checksums,
    and multipart ETags are not MD5s). An empty list means every file the
    manifest names is present at its declared size.
    """
    manifest = read_manifest(snapshot_dir)
    if manifest is None:
        return []
    problems = []
    for entry in manifest.files:
        url = entry.get("url", "")
        rel = (
            url[len(S3_WORKS_URL) :]
            if url.startswith(S3_WORKS_URL)
            else url.split("/works/", 1)[-1]
        )
        path = Path(snapshot_dir) / rel
        size = (entry.get("meta") or {}).get("content_length")
        if not path.is_file():
            problems.append(f"missing {rel}")
        elif size is not None and path.stat().st_size != int(size):
            problems.append(f"size mismatch {rel}: {path.stat().st_size} != {size}")
    return problems


def plan_build(
    snapshot_dir: str | Path,
    *,
    target: CorpusTarget | None = None,
    release: str | None = None,
    name: str | None = None,
) -> dict[str, Any]:
    """What :func:`build_release` would do, without writing anything."""
    snapshot_dir = Path(snapshot_dir)
    manifest = read_manifest(snapshot_dir)
    release = release or (manifest.release if manifest else None)
    served = target or Config.get_target()
    build_name = name or release
    location = (
        backend_for(served).build_target(served, build_name).display()
        if build_name
        else None
    )
    return {
        "release": release,
        "name": build_name,
        "backend": served.backend,
        "location": location,
        "served": served.display(),
        "partitions": len(list_partitions(snapshot_dir)),
        "manifest_record_count": manifest.record_count if manifest else None,
        "problems": verify_snapshot(snapshot_dir),
    }


def build_release(
    snapshot_dir: str | Path,
    *,
    target: CorpusTarget | None = None,
    release: str | None = None,
    name: str | None = None,
    batch_size: int = 5_000,
    apply_deleted_ids: bool = True,
    verify: bool = True,
    store_raw: bool = False,
    progress: Progress | None = None,
) -> dict[str, Any]:
    """Build a release into its own location and return a summary.

    Args:
        snapshot_dir: Local copy of ``s3://openalex/data/jsonl/works/``.
        target: The SERVED corpus; the build goes beside it. Default: the
            configured one.
        release: Snapshot date; default ``manifest.json``'s ``date``.
        name: Build name (default: ``release``); a SQLite build goes to
            ``releases/<name>/``, a PostgreSQL one to ``<schema>__b<name>``.
        apply_deleted_ids: Remove works listed in ``deleted_ids.csv.gz``.
        verify: Refuse when the snapshot does not match its manifest.
        progress: Called with one human-readable line per step.

    Raises:
        ValueError: no release date, or no partitions found.
        RuntimeError: the build already completed, or belongs to another
            release, or the snapshot fails verification.
    """
    say = progress or (lambda _msg: None)
    snapshot_dir = Path(snapshot_dir)
    manifest = read_manifest(snapshot_dir)
    release = release or (manifest.release if manifest else None)
    if not release:
        raise ValueError(
            f"no release date: {snapshot_dir} has no manifest.json; pass release="
        )
    partitions = list_partitions(snapshot_dir)
    if not partitions:
        raise ValueError(f"no updated_date=*/*.gz partitions under {snapshot_dir}")
    if verify:
        problems = verify_snapshot(snapshot_dir)
        if problems:
            head = "; ".join(problems[:5])
            raise RuntimeError(
                f"snapshot does not match its manifest ({len(problems)} problems: "
                f"{head}). Finish the download, or pass verify=False."
            )

    served = target or Config.get_target()
    build = backend_for(served).build_target(served, name or release)
    say(f"build {name or release} -> {build.display()}")

    writer = open_writer(build)
    try:
        meta = writer.read_meta()
        if meta.get("build_completed"):
            raise RuntimeError(
                f"{build.display()} is already a completed build of "
                f"{meta.get('release')}; promote it, or remove it to rebuild."
            )
        if meta.get("release") and meta["release"] != release:
            raise RuntimeError(
                f"{build.display()} holds a partial build of {meta['release']}, "
                f"not {release}; remove it or choose another name."
            )
        writer.write_meta(
            {
                "release": release,
                "last_sync_date": release,
                "backend": writer.backend.name,
                "builder_version": _version(),
                "build_started": meta.get("build_started") or _now(),
                "manifest_record_count": (manifest.record_count if manifest else "")
                or "",
            }
        )

        done = writer.done_files()
        bad_lines: list[str] = []
        for index, path in enumerate(partitions, 1):
            key = str(path.relative_to(snapshot_dir))
            if key in done:
                continue
            records = (
                parse_work(d, store_raw=store_raw)
                for d in iter_records(path, bad_lines)
            )
            count = writer.write_file(key, records, batch_size)
            say(f"[{index}/{len(partitions)}] {key}: {count} records")

        meta = writer.read_meta()
        if apply_deleted_ids and "deleted_ids_applied" not in meta:
            removed = writer.delete_ids(iter_deleted_ids(snapshot_dir))
            writer.write_meta({"deleted_ids_applied": removed})
            say(f"deleted/merged ids removed: {removed}")

        say("building indexes and full-text index")
        counts = writer.finish()
        summary = {
            **counts,
            "records_read": writer.records_written(),
            "bad_lines": len(bad_lines),
            "newest_publication_date": (
                writer.conn.execute(LATEST_PUBLICATION_SQL).fetchone()["newest"] or ""
            ),
            "title_hash_version": TITLE_HASH_VERSION,
            "build_completed": _now(),
        }
        writer.write_meta(summary)
        writer.seal()
        final = writer.read_meta()
    finally:
        writer.close()

    return {
        "name": name or release,
        "release": release,
        "backend": build.backend,
        "location": build.display(),
        "total_works": int(final["total_works"]),
        "fts_total_indexed": int(final["fts_total_indexed"]),
        "records_read": int(final["records_read"]),
        "deleted_ids_applied": int(final.get("deleted_ids_applied") or 0),
        "manifest_record_count": final.get("manifest_record_count") or None,
        "build_started": final["build_started"],
        "build_completed": final["build_completed"],
    }


# EOF
