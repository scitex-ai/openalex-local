"""Shared test fixtures for openalex_local tests.

Module-import-time also wires subprocess coverage (parallel +
COVERAGE_PROCESS_START + an idempotent .pth shim). `os.environ.setdefault`
would be a no-op here because pytest-cov has already set COVERAGE_FILE to
a tmp dir by the time conftest is loaded — we force-set instead.

See: scitex_dev skill leaf 05_development_06_subprocess-coverage.md.
"""
from __future__ import annotations

import contextlib
import os
import sys
import sysconfig
from pathlib import Path

import pytest

_PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Pin coverage's data file at the repo root and point process_startup at
# our pyproject so child interpreters configure themselves correctly.
os.environ["COVERAGE_PROCESS_START"] = str(_PROJECT_ROOT / "pyproject.toml")
os.environ["COVERAGE_FILE"] = str(_PROJECT_ROOT / ".coverage")


def _ensure_subprocess_coverage_shim() -> None:
    """Drop an idempotent .pth file in site-packages that auto-starts
    coverage in every child Python interpreter via
    ``coverage.process_startup()``.
    """
    purelib = Path(sysconfig.get_paths()["purelib"])
    pth = purelib / "_openalex_local_subprocess_coverage.pth"
    shim = (
        "import os, coverage\n"
        "if os.environ.get('COVERAGE_PROCESS_START'):\n"
        "    coverage.process_startup()\n"
    )
    try:
        if not pth.exists() or pth.read_text() != shim:
            pth.write_text(shim)
    except OSError:
        # site-packages may be read-only (e.g. system Python); silently
        # skip — local dev venvs are writable and that's where this matters.
        pass


_ensure_subprocess_coverage_shim()


from openalex_local._core.config import Config


# Sample OpenAlex IDs for testing (known to exist in most datasets)
SAMPLE_OPENALEX_IDS = [
    "W2741809807",  # "The state of OA" - well-known paper
    "W2100837269",  # Nature paper
]

# Sample DOIs for testing
SAMPLE_DOIS = [
    "10.7717/peerj.4375",  # "The state of OA"
]


@pytest.fixture
def sample_openalex_id():
    """Return a sample OpenAlex ID."""
    return SAMPLE_OPENALEX_IDS[0]


@pytest.fixture
def sample_doi():
    """Return a sample DOI."""
    return SAMPLE_DOIS[0]


@pytest.fixture
def db_available():
    """Whether the corpus is reachable AND holds a works table.

    Both halves, deliberately. The previous version asked only whether a FILE
    existed, so an empty or half-built database counted as available and every
    test guarded by it then failed one layer down on a missing table.
    """
    from openalex_local._core.db import corpus_available

    Config.reset()
    return corpus_available()


#: CI points this at its throwaway service container. Nothing else is read:
#: in particular NOT ``SCITEX_STORE_DSN``, which on a fleet host names the
#: shared store, and these tests create and drop schemas.
TEST_PG_DSN_ENV = "OPENALEX_LOCAL_TEST_PG_DSN"


@pytest.fixture(scope="session")
def pg_dsn():
    """A disposable PostgreSQL: the CI service, or a private initdb cluster.

    Skips (visibly, with the reason) when neither is available.
    """
    configured = os.environ.get(TEST_PG_DSN_ENV)
    if configured:
        yield configured
        return
    from scitex_dev.store.testing import ephemeral_cluster_dsn

    try:
        cluster = ephemeral_cluster_dsn()
        dsn = cluster.__enter__()
    except RuntimeError as exc:
        pytest.skip(f"no disposable PostgreSQL: {exc}")
    try:
        yield dsn
    finally:
        cluster.__exit__(None, None, None)


@contextlib.contextmanager
def scoped_env(updates):
    """Set (value) or unset (None) environment variables; restore on exit."""
    saved = {name: os.environ.get(name) for name in updates}
    try:
        for name, value in updates.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = str(value)
        yield
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


@pytest.fixture
def isolated_corpus_env(tmp_path):
    """No user/project config, no OPENALEX_LOCAL_* env, a private SCITEX_DIR.

    The corpus resolver reads env, ``./.scitex`` and ``$SCITEX_DIR``; a test
    that touches it must not see the developer's real settings (or the
    fleet's), so all three are pinned to ``tmp_path``.
    """
    from openalex_local._core.db import close_db

    updates = {n: None for n in os.environ if n.startswith("OPENALEX_LOCAL_")}
    updates.pop(TEST_PG_DSN_ENV, None)
    updates["SCITEX_DIR"] = str(tmp_path / "scitex")
    cwd = os.getcwd()
    with scoped_env(updates):
        os.chdir(tmp_path)
        Config.reset()
        close_db()
        try:
            yield tmp_path
        finally:
            close_db()
            Config.reset()
            os.chdir(cwd)


@pytest.fixture
def reset_config():
    """Reset configuration before and after test."""
    Config.reset()
    yield
    Config.reset()


@pytest.fixture
def sample_work_data():
    """Return sample OpenAlex API response data."""
    return {
        "id": "https://openalex.org/W2741809807",
        "doi": "https://doi.org/10.7717/peerj.4375",
        "title": "The state of OA: a large-scale analysis of the prevalence and impact of Open Access articles",
        "publication_year": 2018,
        "authorships": [
            {"author": {"display_name": "Heather Piwowar"}},
            {"author": {"display_name": "Jason Priem"}},
            {"author": {"display_name": "Vincent Larivière"}},
            {"author": {"display_name": "Juan Pablo Alperin"}},
            {"author": {"display_name": "Lisa Matthias"}},
            {"author": {"display_name": "Bree Norlander"}},
            {"author": {"display_name": "Ashley Farley"}},
            {"author": {"display_name": "Jevin West"}},
            {"author": {"display_name": "Stefanie Haustein"}},
        ],
        "abstract_inverted_index": {
            "Despite": [0],
            "growing": [1],
            "interest": [2],
            "in": [3, 15],
            "Open": [4],
            "Access": [5],
        },
        "primary_location": {
            "source": {
                "display_name": "PeerJ",
                "issn": ["2167-8359"],
                "host_organization_name": "PeerJ",
            }
        },
        "biblio": {
            "volume": "6",
            "issue": None,
            "first_page": "e4375",
        },
        "type": "journal-article",
        "cited_by_count": 1500,
        "concepts": [
            {"display_name": "Open access", "score": 0.95},
            {"display_name": "Citation", "score": 0.85},
        ],
        "topics": [
            {"display_name": "Scholarly Communication", "subfield": {"display_name": "Library Science"}},
        ],
        "open_access": {
            "is_oa": True,
            "oa_url": "https://peerj.com/articles/4375/",
        },
        "referenced_works": [
            "https://openalex.org/W123",
            "https://openalex.org/W456",
        ],
    }
