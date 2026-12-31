#!/usr/bin/env python3
# File: tests/test_db_build_cli.py
"""`openalex-local db build | list | promote | rollback` end to end (SQLite)."""

from __future__ import annotations

import json

import pytest
from _snapshot_fixture import make_snapshot
from click.testing import CliRunner
from openalex_local._cli.cli import cli


@pytest.fixture
def snap(isolated_corpus_env):
    return make_snapshot(isolated_corpus_env / "snap", release="2026-10-14")


def _run(*args):
    return CliRunner().invoke(cli, ["db", *args])


class TestDbBuildCli:
    def test_build_without_yes_exits_2(self, snap):
        # Arrange
        args = ("build", str(snap))
        # Act
        result = _run(*args)
        # Assert
        assert result.exit_code == 2

    def test_build_dry_run_reports_the_plan_and_writes_nothing(
        self, snap, isolated_corpus_env
    ):
        # Arrange
        args = ("build", str(snap), "--dry-run")
        # Act
        plan = json.loads(_run(*args).output)
        # Assert
        assert (
            plan["release"],
            plan["partitions"],
            plan["problems"],
            (isolated_corpus_env / "scitex").exists(),
        ) == ("2026-10-14", 2, [], False)

    def test_build_then_promote_serves_the_release(self, snap):
        # Arrange
        _run("build", str(snap), "--yes", "--quiet")
        # Act
        result = _run("promote", "2026-10-14", "--yes")
        # Assert
        assert json.loads(result.output)["release"] == "2026-10-14"

    def test_promote_without_yes_exits_2(self, snap):
        # Arrange
        _run("build", str(snap), "--yes", "--quiet")
        # Act
        result = _run("promote", "2026-10-14")
        # Assert
        assert result.exit_code == 2

    def test_rollback_without_previous_fails_with_message(self, snap):
        # Arrange
        _run("build", str(snap), "--yes", "--quiet")
        _run("promote", "2026-10-14", "--yes")
        # Act
        result = _run("rollback", "--yes")
        # Assert
        assert result.exit_code == 1 and "nothing to roll back to" in result.output

    def test_list_shows_the_served_release(self, snap):
        # Arrange
        _run("build", str(snap), "--yes", "--quiet")
        _run("promote", "2026-10-14", "--yes")
        # Act
        rows = json.loads(_run("list", "--json").output)
        # Assert
        assert [r["release"] for r in rows if r["role"] == "served"] == ["2026-10-14"]


# EOF
