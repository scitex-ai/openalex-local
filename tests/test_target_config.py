#!/usr/bin/env python3
# File: tests/test_target_config.py
"""Which corpus is served: the backend switch and its resolution order.

explicit > env (OPENALEX_LOCAL_*) > ./.scitex/openalex-local/config.yaml >
$SCITEX_DIR/openalex-local/config.yaml > default (sqlite).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import scoped_env
from openalex_local._core.config import Config
from openalex_local._core.target import MissingDsnError, redact, resolve_target

PG = "postgresql://reader:secret@db.invalid:5432/scitex"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _user_config(root: Path) -> Path:
    return root / "scitex" / "openalex-local" / "config.yaml"


def _project_config(root: Path) -> Path:
    return root / ".scitex" / "openalex-local" / "config.yaml"


class TestBackendSwitch:
    def test_env_selects_postgresql_with_default_schema(self, isolated_corpus_env):
        # Arrange
        env = {"OPENALEX_LOCAL_BACKEND": "postgresql", "OPENALEX_LOCAL_PG_DSN": PG}
        # Act
        with scoped_env(env):
            target = resolve_target()
        # Assert
        assert (target.backend, target.location, target.schema) == (
            "postgresql",
            PG,
            "openalex",
        )

    def test_user_config_selects_sqlite_path(self, isolated_corpus_env):
        # Arrange
        _write(
            _user_config(isolated_corpus_env),
            "backend: sqlite\nsqlite_path: /srv/oa.db\n",
        )
        # Act
        target = resolve_target()
        # Assert
        assert (target.backend, target.location) == ("sqlite", "/srv/oa.db")

    def test_project_config_wins_over_user_config(self, isolated_corpus_env):
        # Arrange
        _write(_user_config(isolated_corpus_env), "backend: sqlite\n")
        _write(
            _project_config(isolated_corpus_env),
            f"backend: postgresql\npostgresql_dsn: {PG}\npostgresql_schema: oa_test\n",
        )
        # Act
        target = resolve_target()
        # Assert
        assert (target.backend, target.schema) == ("postgresql", "oa_test")

    def test_env_wins_over_config_files(self, isolated_corpus_env):
        # Arrange
        _write(
            _project_config(isolated_corpus_env),
            f"backend: postgresql\npostgresql_dsn: {PG}\n",
        )
        # Act
        with scoped_env({"OPENALEX_LOCAL_BACKEND": "sqlite"}):
            target = resolve_target()
        # Assert
        assert target.backend == "sqlite"

    def test_postgresql_without_dsn_is_refused(self, isolated_corpus_env):
        # Arrange
        env = {"OPENALEX_LOCAL_BACKEND": "postgresql", "OPENALEX_LOCAL_PG_DSN": None}
        # Act
        resolving = pytest.raises(MissingDsnError, match="OPENALEX_LOCAL_PG_DSN")
        # Assert
        with scoped_env(env), resolving:
            resolve_target()

    def test_postgresql_never_falls_back_to_the_fleet_store(self, isolated_corpus_env):
        # Arrange: a fleet store address is set, but it must NOT be used
        env = {
            "OPENALEX_LOCAL_BACKEND": "postgresql",
            "OPENALEX_LOCAL_PG_DSN": None,
            "SCITEX_STORE_DSN": "postgresql://reader@store.invalid:55432/scitex",
        }
        # Act
        resolving = pytest.raises(MissingDsnError)
        # Assert
        with scoped_env(env), resolving:
            resolve_target()

    def test_postgresql_in_config_file_without_dsn_is_refused(
        self, isolated_corpus_env
    ):
        # Arrange
        _write(_project_config(isolated_corpus_env), "backend: postgresql\n")
        # Act
        resolving = pytest.raises(MissingDsnError, match="postgresql_dsn")
        # Assert
        with resolving:
            resolve_target()

    def test_server_info_reports_the_missing_dsn_instead_of_crashing(
        self, isolated_corpus_env
    ):
        # Arrange
        from openalex_local._server import info

        env = {"OPENALEX_LOCAL_BACKEND": "postgresql"}
        # Act
        with scoped_env(env):
            Config.reset()
            report = info()
        # Assert
        assert (
            report["status"] == "error" and "OPENALEX_LOCAL_PG_DSN" in report["error"]
        )

    def test_set_dsn_with_a_dsn_selects_postgresql(self, isolated_corpus_env):
        # Arrange
        dsn = PG
        # Act
        Config.set_dsn(dsn)
        # Assert
        assert Config.get_target().backend == "postgresql"

    def test_unknown_backend_name_is_refused(self, isolated_corpus_env):
        # Arrange
        env = {"OPENALEX_LOCAL_BACKEND": "mysql"}
        # Act
        resolving = pytest.raises(ValueError, match="unknown corpus backend")
        # Assert
        with scoped_env(env), resolving:
            resolve_target()

    def test_unsafe_schema_name_is_refused(self, isolated_corpus_env):
        # Arrange
        env = {
            "OPENALEX_LOCAL_BACKEND": "postgresql",
            "OPENALEX_LOCAL_PG_DSN": PG,
            "OPENALEX_LOCAL_PG_SCHEMA": "x; DROP TABLE works",
        }
        # Act
        resolving = pytest.raises(ValueError, match="invalid PostgreSQL schema")
        # Assert
        with scoped_env(env), resolving:
            resolve_target()

    def test_sqlite_backend_refuses_a_dsn_as_path(self, isolated_corpus_env):
        # Arrange
        env = {"OPENALEX_LOCAL_BACKEND": "sqlite", "OPENALEX_LOCAL_SQLITE_PATH": PG}
        # Act
        resolving = pytest.raises(ValueError, match="needs a file path")
        # Assert
        with scoped_env(env), resolving:
            resolve_target()


class TestRedaction:
    @pytest.mark.parametrize(
        "dsn, expected",
        [
            (PG, "postgresql://reader:***@db.invalid:5432/scitex"),
            ("host=x password=hunter2 dbname=y", "host=x password=*** dbname=y"),
            (
                "postgresql://reader@db.invalid/scitex",
                "postgresql://reader@db.invalid/scitex",
            ),
        ],
    )
    def test_redact_removes_passwords_only(self, dsn, expected):
        # Arrange
        raw = dsn
        # Act
        shown = redact(raw)
        # Assert
        assert shown == expected


# EOF
