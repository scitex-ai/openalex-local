#!/usr/bin/env python3
# File: tests/test_docs_workflow_permissions.py
"""The docs caller grants what the shared docs workflow asks for.

GitHub compares the permissions of every job in a called workflow with those
of the calling job before anything runs, skipped jobs included. If one is
missing the whole run ends as ``startup_failure``: no job, no log, no docs.
"""

from pathlib import Path

import pytest
import yaml

WORKFLOW = (
    Path(__file__).resolve().parents[1]
    / ".github/workflows/rtd-sphinx-build-on-ubuntu-latest.yml"
)


@pytest.mark.parametrize("scope", ["contents", "pull-requests"])
def test_docs_caller_grants_write_to_the_shared_workflow(scope):
    # Arrange
    jobs = yaml.safe_load(WORKFLOW.read_text())["jobs"]
    # Act
    granted = jobs["sphinx-via-org-reusable"].get("permissions", {})
    # Assert
    assert granted.get(scope) == "write"
