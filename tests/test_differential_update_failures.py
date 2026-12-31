#!/usr/bin/env python3
# File: tests/test_differential_update_failures.py
"""A failed differential update must not move the sync date.

The sync date says "everything up to here is in the corpus". An update that
moves it past a partition it did not ingest skips that partition for good:
the next run only looks at later dates. These tests run the real updater
script against a real PostgreSQL, with an ``aws`` command on PATH that serves
a small local directory instead of S3.
"""

import gzip
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from _snapshot_fixture import work

SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "scripts"
    / "database"
    / "10_differential_update.py"
)

#: ``aws s3 ls|sync`` over a local directory. A partition holding a file named
#: ``unavailable`` fails to sync, the way an interrupted download does.
AWS = """#!/bin/sh
bucket='{bucket}'
[ -e "$bucket/listing-fails" ] && exit 7
case "$2" in
  ls) for d in "$bucket"/updated_date=*/; do echo "PRE $(basename "$d")/"; done ;;
  sync)
    part="$bucket/$(basename "$3")"
    [ -e "$part/unavailable" ] && exit 1
    for f in "$part"/*.gz; do [ -e "$f" ] && cp "$f" "$4/"; done
    exit 0 ;;
esac
"""


class Update:
    """One corpus schema, one local bucket, and the updater run against them."""

    def __init__(self, dsn, root):
        import psycopg

        self.dsn = dsn
        self.root = root
        self.schema = f"oalex_test_{uuid.uuid4().hex[:12]}"
        self.bucket = root / "bucket"
        self.bucket.mkdir()
        bin_dir = root / "bin"
        bin_dir.mkdir()
        aws = bin_dir / "aws"
        aws.write_text(AWS.format(bucket=self.bucket))
        aws.chmod(0o700)
        self.env = {
            **os.environ,
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "OPENALEX_LOCAL_BACKEND": "postgresql",
            "OPENALEX_LOCAL_PG_DSN": dsn,
            "OPENALEX_LOCAL_PG_SCHEMA": self.schema,
        }
        self.conn = psycopg.connect(dsn, autocommit=True)
        self.conn.execute(f"CREATE SCHEMA {self.schema}")
        self.conn.execute(f"SET search_path TO {self.schema}")

    def set_checkpoint(self, date):
        self.conn.execute("CREATE TABLE _metadata (key TEXT PRIMARY KEY, value TEXT)")
        self.conn.execute(
            "INSERT INTO _metadata VALUES ('last_sync_date', %s)", (date,)
        )

    def publish(self, date, *lines):
        partition = self.bucket / f"updated_date={date}"
        partition.mkdir()
        with gzip.open(partition / "part_0000.gz", "wt", encoding="utf-8") as handle:
            for line in lines:
                text = line if isinstance(line, str) else json.dumps(line)
                handle.write(text + "\n")

    def run(self, *args, **env):
        return subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--snapshot-dir",
                str(self.root / "snapshot"),
                *args,
            ],
            env={**self.env, **env},
            cwd=self.root,
            text=True,
            capture_output=True,
        )

    def checkpoint(self):
        row = self.conn.execute(
            "SELECT value FROM _metadata WHERE key = 'last_sync_date'"
        ).fetchone()
        return row[0] if row else None

    def ids(self):
        rows = self.conn.execute("SELECT openalex_id FROM works ORDER BY 1").fetchall()
        return [row[0] for row in rows]

    def close(self):
        self.conn.execute(f"DROP SCHEMA {self.schema} CASCADE")
        self.conn.close()


@pytest.fixture
def update(pg_dsn, isolated_corpus_env):
    """Two new partitions (W1, W2) upstream of a corpus synced to 2026-11-01."""
    harness = Update(pg_dsn, isolated_corpus_env)
    harness.set_checkpoint("2026-11-01")
    harness.publish("2026-11-02", work("W1", "First", "one", None, 2026))
    harness.publish("2026-11-03", work("W2", "Second", "two", None, 2026))
    try:
        yield harness
    finally:
        harness.close()


def test_complete_update_moves_the_checkpoint(update):
    # Arrange
    expected = (0, "2026-11-03", ["W1", "W2"])
    # Act
    result = update.run()
    # Assert
    assert (result.returncode, update.checkpoint(), update.ids()) == expected, (
        result.stderr
    )


def test_failed_download_keeps_the_checkpoint(update):
    # Arrange
    reason = "CalledProcessError"
    (update.bucket / "updated_date=2026-11-02" / "unavailable").touch()
    # Act
    result = update.run()
    # Assert
    assert (reason in result.stderr, update.checkpoint()) == (True, "2026-11-01"), (
        result.stderr
    )


def test_rerun_after_a_failed_download_ingests_every_partition(update):
    # Arrange
    broken = update.bucket / "updated_date=2026-11-02" / "unavailable"
    broken.touch()
    update.run()
    broken.unlink()
    # Act
    result = update.run()
    # Assert
    assert (update.ids(), update.checkpoint()) == (["W1", "W2"], "2026-11-03"), (
        result.stderr
    )


def test_empty_partition_keeps_the_checkpoint(update):
    # Arrange
    reason = "missing or empty: updated_date=2026-11-02"
    (update.bucket / "updated_date=2026-11-02" / "part_0000.gz").unlink()
    # Act
    result = update.run()
    # Assert
    assert (reason in result.stderr, update.checkpoint()) == (True, "2026-11-01"), (
        result.stderr
    )


def test_malformed_record_keeps_the_checkpoint(update):
    # Arrange
    reason = "JSONDecodeError"
    update.publish("2026-11-04", "malformed JSON")
    # Act
    result = update.run()
    # Assert
    assert (reason in result.stderr, update.checkpoint()) == (True, "2026-11-01"), (
        result.stderr
    )


def test_failed_listing_is_an_error_not_no_updates(update):
    # Arrange
    reason = "non-zero exit status 7"
    (update.bucket / "listing-fails").touch()
    # Act
    result = update.run()
    # Assert
    assert (reason in result.stderr, update.checkpoint()) == (True, "2026-11-01"), (
        result.stderr
    )


def test_missing_checkpoint_asks_for_since(update):
    """A guessed 30-day window would skip everything older, silently."""
    # Arrange
    update.conn.execute("DELETE FROM _metadata")
    # Act
    result = update.run()
    # Assert
    assert (result.returncode, "Pass --since" in result.stderr) == (1, True)


def test_explicit_dsn_uses_the_checkpoint_of_that_corpus(update):
    """``--dsn`` names the corpus AND its checkpoint, not the default corpus."""
    # Arrange
    default_corpus = {"OPENALEX_LOCAL_BACKEND": "sqlite", "OPENALEX_LOCAL_PG_DSN": ""}
    # Act
    result = update.run("--dsn", update.dsn, **default_corpus)
    # Assert
    assert (result.returncode, update.checkpoint()) == (0, "2026-11-03"), result.stderr


def test_an_update_of_a_corpus_without_title_hashes_succeeds(update):
    # Arrange
    update.run()
    update.conn.execute("ALTER TABLE works DROP COLUMN title_hash")
    update.publish("2026-11-04", work("W3", "Third", "three", None, 2026))
    # Act
    update.run()
    # Assert
    assert update.ids() == ["W1", "W2", "W3"]


# EOF
