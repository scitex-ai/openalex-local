#!/usr/bin/env python3
# File: tests/test_dependency_metadata.py
"""The base install must not require awscli.

awscli is the ``aws`` command the snapshot download scripts shell out to; no
module imports it. As an unbounded base requirement (``awscli>=1.0``) it let a
resolver installing openalex-local next to a current boto3 pick awscli 1.11.18,
whose botocore==1.4.75 broke boto3 (``uv pip check``: boto3 requires
botocore>=1.44.18,<1.45.0). It now lives in the ``download`` extra with a floor.

These assert on the installed distribution's metadata (what a resolver reads),
not on pyproject text and not on what happens to be installed.
"""

from importlib.metadata import requires

import pytest
from packaging.requirements import Requirement
from packaging.version import Version


@pytest.fixture
def requirements():
    return [Requirement(r) for r in requires("openalex-local") or []]


def _in_extra(req, extra):
    return req.marker is not None and req.marker.evaluate({"extra": extra})


def test_base_install_does_not_require_awscli(requirements):
    # Arrange
    unconditional = [r for r in requirements if r.marker is None]
    # Act
    base = {r.name.lower() for r in unconditional}
    # Assert
    assert "awscli" not in base


def test_download_extra_provides_awscli(requirements):
    # Arrange
    extra = "download"
    # Act
    names = {r.name.lower() for r in requirements if _in_extra(r, extra)}
    # Assert
    assert "awscli" in names


def test_download_extra_awscli_floor_excludes_ancient_releases(requirements):
    # Arrange
    awscli = next(
        r
        for r in requirements
        if r.name.lower() == "awscli" and _in_extra(r, "download")
    )
    # Act
    allows_ancient = awscli.specifier.contains(Version("1.11.18"))
    # Assert
    assert allows_ancient is False
