#!/usr/bin/env python3
# File: src/openalex_local/_build/__init__.py
"""Build, promote and roll back OpenAlex releases — SQLite or PostgreSQL.

    download_release(dir)   # s3://openalex/data/jsonl/works/ -> dir
    build_release(dir)      # new corpus beside the served one
    promote(name)           # atomic switch; current kept as previous
    rollback()              # switch back

The backend and the served location come from the package config
(:mod:`openalex_local._core.target`).
"""

from .download import download_release
from .loader import build_release, plan_build, verify_snapshot
from .releases import list_builds, promote, rollback

__all__ = [
    "build_release",
    "download_release",
    "list_builds",
    "plan_build",
    "promote",
    "rollback",
    "verify_snapshot",
]

# EOF
