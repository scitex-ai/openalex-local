#!/usr/bin/env python3
# Timestamp: 2026-12-14
"""Build a release from an OpenAlex snapshot — either backend.

A thin wrapper over the package builder (``openalex-local db build``): it
writes a NEW corpus beside the served one (``releases/<release>/openalex.db``
for SQLite, schema ``<schema>__b<release>`` for PostgreSQL), applies the
deleted/merged-ids list, builds the full-text index and records the release
date and counts. Serve it with ``openalex-local db promote <release> --yes``.

The backend comes from ``OPENALEX_LOCAL_BACKEND`` / ``.scitex`` config
(default ``sqlite``).

Usage:
    python 02_build_database.py [--snapshot-dir PATH] [--release DATE] [--dsn DSN]
"""

import argparse
import sys
from pathlib import Path

from openalex_local._build import build_release
from openalex_local._core.target import resolve_target

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_SNAPSHOT_DIR = PROJECT_ROOT / "data" / "snapshot" / "works"


def main() -> int:
    parser = argparse.ArgumentParser(description="Build an OpenAlex release")
    parser.add_argument("--snapshot-dir", type=Path, default=DEFAULT_SNAPSHOT_DIR)
    parser.add_argument("--release", default=None, help="default: manifest.json date")
    parser.add_argument("--name", default=None, help="build name (default: release)")
    parser.add_argument(
        "--dsn", default=None, help="served corpus: SQLite path or PostgreSQL DSN"
    )
    parser.add_argument("--batch-size", type=int, default=5_000)
    parser.add_argument("--store-raw", action="store_true")
    args = parser.parse_args()

    target = resolve_target(location=args.dsn) if args.dsn else None
    summary = build_release(
        args.snapshot_dir,
        target=target,
        release=args.release,
        name=args.name,
        batch_size=args.batch_size,
        store_raw=args.store_raw,
        progress=lambda line: sys.stdout.write(line + "\n"),
    )
    sys.stdout.write(f"{summary}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
