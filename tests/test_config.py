#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# File: tests/test_config.py
"""Tests for openalex_local._core.config.

Corpus RESOLUTION (backend, path/DSN, schema; env and config files) is
tested in ``test_target_config.py``; this file covers the per-process cache
and the access mode.
"""

import os

import pytest

from openalex_local._core.config import Config


class TestConfig:
    """Test Config class."""

    def setup_method(self):
        """Reset Config before each test."""
        Config.reset()
        # Clear environment variables
        self._original_env = {}
        for key in [
            "OPENALEX_LOCAL_API_URL",
            "OPENALEX_LOCAL_MODE",
        ]:
            self._original_env[key] = os.environ.pop(key, None)

    def teardown_method(self):
        """Restore environment after each test."""
        Config.reset()
        for key, value in self._original_env.items():
            if value is not None:
                os.environ[key] = value

    def test_get_mode_default_is_auto(self):
        """Test that the default internal mode is auto."""
        # Arrange
        Config.reset()
        # Act
        mode = Config._mode
        # Assert
        assert mode == "auto"

    def test_get_mode_returns_http_when_api_url_env_set(self):
        """Test that mode is http when OPENALEX_LOCAL_API_URL is set."""
        # Arrange
        os.environ["OPENALEX_LOCAL_API_URL"] = "http://localhost:8080"
        # Act
        mode = Config.get_mode()
        # Assert
        assert mode == "http"

    def test_set_api_url_changes_mode_to_http(self):
        """Test that set_api_url switches the mode to http."""
        # Arrange
        Config.set_api_url("http://example.com:1234")
        # Act
        mode = Config.get_mode()
        # Assert
        assert mode == "http"

    def test_set_api_url_stores_the_url(self):
        """Test that set_api_url records the supplied URL."""
        # Arrange
        Config.set_api_url("http://example.com:1234")
        # Act
        url = Config.get_api_url()
        # Assert
        assert url == "http://example.com:1234"

    def test_get_api_url_default_is_localhost(self):
        """Test the default API URL points at localhost."""
        # Arrange
        Config.reset()
        # Act
        url = Config.get_api_url()
        # Assert
        assert url == "http://localhost:31292"

    def test_get_api_url_reads_from_env(self):
        """Test the API URL is read from the environment."""
        # Arrange
        os.environ["OPENALEX_LOCAL_API_URL"] = "http://custom:9999"
        Config.reset()
        # Act
        url = Config.get_api_url()
        # Assert
        assert url == "http://custom:9999"

    def test_set_dsn_stores_the_dsn(self):
        """Test set_dsn records the supplied connection string."""
        # Arrange
        chosen = "postgresql://reader@example.invalid:55432/scitex"
        # Act
        Config.set_dsn(chosen)
        stored = Config.get_dsn()
        # Assert
        assert stored == chosen

    def test_set_dsn_switches_mode_to_db(self):
        """Test set_dsn switches the mode to db."""
        # Arrange
        Config.set_dsn("postgresql://reader@example.invalid:55432/scitex")
        # Act
        mode = Config.get_mode()
        # Assert
        assert mode == "db"

    def test_set_dsn_with_a_path_selects_the_sqlite_backend(self):
        """A filesystem path names a SQLite corpus (the default backend)."""
        # Arrange
        path = "/data/openalex.db"
        # Act
        Config.set_dsn(path)
        # Assert
        assert (Config.get_target().backend, Config.get_dsn()) == ("sqlite", path)

    def test_set_dsn_refuses_an_empty_value(self):
        """An empty setting is a mistake, not a request for the default."""
        # Arrange
        empty = "   "
        # Act
        ctx = pytest.raises(ValueError)
        # Assert
        with ctx:
            Config.set_dsn(empty)

    def test_reset_clears_the_dsn(self):
        """Test that reset clears the stored DSN."""
        # Arrange
        Config.set_dsn("postgresql://reader@example.invalid:55432/scitex")
        # Act
        Config.reset()
        # Assert
        assert Config._target is None

    def test_reset_clears_api_url(self):
        """Test that reset clears the stored API URL."""
        # Arrange
        Config.set_api_url("http://test:1234")
        # Act
        Config.reset()
        # Assert
        assert Config._api_url is None

    def test_reset_restores_auto_mode(self):
        """Test that reset restores the auto mode."""
        # Arrange
        Config.set_api_url("http://test:1234")
        # Act
        Config.reset()
        # Assert
        assert Config._mode == "auto"


# EOF
