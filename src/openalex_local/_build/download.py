#!/usr/bin/env python3
# File: src/openalex_local/_build/download.py
"""Download one OpenAlex works release into its own directory.

Reads the CURRENT layout, ``s3://openalex/data/jsonl/works/`` (the older
``s3://openalex/data/works/`` was removed upstream in 2026), anonymously,
with the ``aws`` CLI from the ``download`` extra. ``manifest.json`` and
``deleted_ids.csv.gz`` come along with the partitions. The full release is
about 675 GB (2026-10-14).

Afterwards the copy is checked file by file against the manifest's sizes
(:func:`.loader.verify_snapshot`); ``build_release`` repeats that check.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any

from .loader import verify_snapshot
from .snapshot import S3_WORKS_URL, read_manifest

__all__ = ["download_release", "sync_command"]


def sync_command(dest: Path) -> list[str]:
    """The ``aws s3 sync`` invocation for the works release."""
    return [
        "aws",
        "s3",
        "sync",
        S3_WORKS_URL,
        str(dest),
        "--no-sign-request",
        "--only-show-errors",
    ]


def download_release(dest: str | Path, *, dry_run: bool = False) -> dict[str, Any]:
    """Sync the current works release into ``dest`` and verify it.

    Args:
        dest: Directory that becomes the snapshot directory for
            ``build_release`` (it ends up holding ``manifest.json``).
        dry_run: Return the command without running it.
    """
    dest = Path(dest)
    command = sync_command(dest)
    if dry_run:
        return {"command": command, "dry_run": True}
    if shutil.which("aws") is None:
        raise RuntimeError(
            "the `aws` command is not installed; pip install 'openalex-local[download]'"
        )
    dest.mkdir(parents=True, exist_ok=True)
    subprocess.run(command, check=True)
    manifest = read_manifest(dest)
    problems = verify_snapshot(dest)
    return {
        "command": command,
        "release": manifest.release if manifest else None,
        "record_count": manifest.record_count if manifest else None,
        "problems": problems,
    }


# EOF
