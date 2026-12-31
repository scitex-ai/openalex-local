#!/usr/bin/env python3
# File: tests/_snapshot_fixture.py
"""A tiny OpenAlex works snapshot on disk, in the current S3 layout.

Two partitions and a deleted-ids list, small enough to build in well under a
second, shaped like the real thing (``manifest.json`` with ``date`` and
per-file ``content_length``/``record_count``; ``deleted_ids.csv.gz`` with a
``work_id,deleted_date`` header and full OpenAlex URLs):

* W1  neural network paper, only in the old partition
* W2  appears in BOTH partitions; the newer title must win
* W3  listed in deleted_ids.csv.gz; must be absent after a build
* W4  hippocampus paper, only in the new partition
"""

from __future__ import annotations

import csv
import gzip
import io
import json
from pathlib import Path
from typing import Any

__all__ = ["make_snapshot", "work"]


def _inverted(text: str) -> dict[str, list[int]]:
    index: dict[str, list[int]] = {}
    for pos, word in enumerate(text.split()):
        index.setdefault(word, []).append(pos)
    return index


def work(
    wid: str, title: str, abstract: str, doi: str | None, year: int
) -> dict[str, Any]:
    """One record in the snapshot's JSON shape (the fields the parser reads)."""
    return {
        "id": f"https://openalex.org/{wid}",
        "doi": f"https://doi.org/{doi}" if doi else None,
        "title": title,
        "display_name": title,
        "publication_year": year,
        "publication_date": f"{year}-01-01",
        "type": "article",
        "language": "en",
        "cited_by_count": 3,
        "abstract_inverted_index": _inverted(abstract),
        "authorships": [{"author": {"display_name": "Ada Lovelace"}}],
        "primary_location": {
            "source": {
                "id": "https://openalex.org/S1",
                "display_name": "Journal of Tests",
                "issn": ["1234-5678"],
                "host_organization_name": "Test Press",
            }
        },
        "biblio": {"volume": "1", "issue": "2", "first_page": "3", "last_page": "4"},
        "open_access": {
            "is_oa": True,
            "oa_status": "gold",
            "oa_url": "https://example.org",
        },
        "concepts": [{"display_name": "Testing", "score": 0.9}],
        "topics": [],
        "referenced_works": ["https://openalex.org/W9"],
    }


OLD = [
    work(
        "W1",
        "Deep neural networks for vision",
        "We train neural networks on images.",
        "10.1000/w1",
        2019,
    ),
    work("W2", "Draft title", "An early abstract about memory.", "10.1000/w2", 2020),
    work(
        "W3",
        "Withdrawn neural paper",
        "This neural work was merged away.",
        "10.1000/w3",
        2018,
    ),
]
NEW = [
    work(
        "W2",
        "Hippocampal memory consolidation",
        "Sleep supports memory in the hippocampus.",
        "10.1000/w2",
        2020,
    ),
    work(
        "W4",
        "Place cells in the hippocampus",
        "Recordings of place cells during navigation.",
        "10.1000/w4",
        2021,
    ),
]


def _write_part(path: Path, records: list[dict[str, Any]]) -> dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record) + "\n")
    return {"content_length": path.stat().st_size, "record_count": len(records)}


def make_snapshot(
    root: Path, release: str = "2026-10-14", extra: list | None = None
) -> Path:
    """Write the snapshot under ``root`` and return the works directory."""
    works = Path(root)
    parts = {
        "updated_date=2026-01-01/part_0000.gz": OLD,
        "updated_date=2026-02-01/part_0000.gz": NEW + list(extra or []),
    }
    files = []
    total = 0
    for rel, records in parts.items():
        meta = _write_part(works / rel, records)
        total += meta["record_count"]
        files.append({"url": f"s3://openalex/data/jsonl/works/{rel}", "meta": meta})

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["work_id", "deleted_date"])
    writer.writerow(["https://openalex.org/W3", "2026-08-14"])
    writer.writerow(["https://openalex.org/W999", "2026-08-14"])  # never present
    with gzip.open(works / "deleted_ids.csv.gz", "wt", encoding="utf-8") as handle:
        handle.write(buf.getvalue())

    manifest = {
        "date": release,
        "format": "jsonl",
        "entity": "works",
        "record_count": total,
        "content_length": sum(f["meta"]["content_length"] for f in files),
        "files": files,
    }
    (works / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return works


# EOF
