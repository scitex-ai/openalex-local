#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# File: src/openalex_local/_build/snapshot.py
"""Read a downloaded OpenAlex works snapshot.

CURRENT S3 LAYOUT (checked 2026-12-14; release 2026-10-14)::

    s3://openalex/data/jsonl/works/manifest.json        {"date", "record_count",
                                                          "content_length", "files"}
    s3://openalex/data/jsonl/works/deleted_ids.csv.gz   work_id,deleted_date
    s3://openalex/data/jsonl/works/updated_date=YYYY-MM-DD/part_NNNN.gz

The pre-2026 layout (``s3://openalex/data/works/``, manifest named
``manifest``, merged ids under ``data/merged_ids/works/*.csv.gz`` with an
``id`` column) no longer exists upstream; local copies in that layout are
still read.

A snapshot directory is the local copy of ``.../works/``.
"""

from __future__ import annotations

import csv
import gzip
import io
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from .parse import normalize_work_id

__all__ = [
    "S3_WORKS_PREFIX",
    "Manifest",
    "iter_deleted_ids",
    "iter_records",
    "list_partitions",
    "read_manifest",
]

S3_BUCKET = "openalex"
S3_WORKS_PREFIX = "data/jsonl/works/"
S3_WORKS_URL = f"s3://{S3_BUCKET}/{S3_WORKS_PREFIX}"

MANIFEST_NAMES = ("manifest.json", "manifest")
DELETED_IDS_NAME = "deleted_ids.csv.gz"
_ID_COLUMNS = ("work_id", "id")


@dataclass(frozen=True)
class Manifest:
    """The parts of ``manifest.json`` a build records and verifies."""

    release: Optional[str]
    record_count: Optional[int]
    content_length: Optional[int]
    files: List[Dict[str, Any]]


def read_manifest(snapshot_dir: Path) -> Optional[Manifest]:
    """The snapshot's manifest, or None when the directory has none."""
    for name in MANIFEST_NAMES:
        path = Path(snapshot_dir) / name
        if path.is_file():
            with open(path, encoding="utf-8") as handle:
                data = json.load(handle)
            return Manifest(
                release=data.get("date"),
                record_count=data.get("record_count"),
                content_length=data.get("content_length"),
                files=list(data.get("entries") or data.get("files") or []),
            )
    return None


def list_partitions(snapshot_dir: Path) -> List[Path]:
    """Every ``updated_date=*/part_*.gz``, oldest partition first.

    The order matters: a work present in two partitions is written twice
    and the newer partition's copy must be the one that stays.
    """
    root = Path(snapshot_dir)
    files: List[Path] = []
    for date_dir in sorted(root.glob("updated_date=*")):
        if date_dir.is_dir():
            files.extend(sorted(date_dir.glob("*.gz")))
    return files


def iter_records(
    path: Path, bad_lines: Optional[List[str]] = None
) -> Iterator[Dict[str, Any]]:
    """Each JSON record of one gzipped JSON Lines partition.

    An undecodable line is skipped and, when ``bad_lines`` is given, noted
    there as ``"<file>:<line>"`` so the build can report how many it lost.
    """
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        for lineno, line in enumerate(handle, 1):
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                if bad_lines is not None:
                    bad_lines.append(f"{path}:{lineno}")


def _deleted_id_files(snapshot_dir: Path) -> List[Path]:
    root = Path(snapshot_dir)
    files = [root / DELETED_IDS_NAME] if (root / DELETED_IDS_NAME).is_file() else []
    legacy = root.parent / "merged_ids" / "works"
    if legacy.is_dir():
        files.extend(sorted(legacy.glob("*.csv.gz")))
    return files


def iter_deleted_ids(snapshot_dir: Path) -> Iterator[str]:
    """Work ids OpenAlex removed or merged away, normalized to ``W123``.

    Reads ``deleted_ids.csv.gz`` (current layout) and, if present, the
    legacy ``merged_ids/works/*.csv.gz`` beside the works directory.
    """
    for path in _deleted_id_files(snapshot_dir):
        with gzip.open(path, "rb") as raw:
            reader = csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8"))
            column = next(
                (c for c in _ID_COLUMNS if c in (reader.fieldnames or [])), None
            )
            if column is None:
                raise ValueError(
                    f"{path}: no work-id column (expected one of {_ID_COLUMNS}, "
                    f"found {reader.fieldnames})"
                )
            for row in reader:
                value = normalize_work_id(row.get(column) or "")
                if value:
                    yield value


# EOF
