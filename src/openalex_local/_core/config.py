#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# File: src/openalex_local/_core/config.py
"""Configuration for openalex_local.

WHICH CORPUS is resolved in exactly one place,
:func:`openalex_local._core.target.resolve_target`: explicit value, then
environment, then project and user ``config.yaml``, then the default
(SQLite at ``<runtime>/openalex.db``). For the PostgreSQL backend with no
DSN configured, :func:`scitex_dev.store.host_store` supplies it.

This module only caches that answer per process and holds the access mode
(direct database vs HTTP relay).
"""

import os as _os
from typing import Optional as _Optional

from .target import CorpusTarget as _CorpusTarget
from .target import resolve_target as _resolve_target

#: The package short name the store primitive keys runtime state on.
PKG = "openalex_local"

#: The corpus store's name within this package (PostgreSQL default DSN).
CORPUS_STORE = "corpus"

DEFAULT_PORT = 31292
DEFAULT_HOST = "0.0.0.0"


def corpus_target() -> _CorpusTarget:
    """The resolved corpus for this process (backend, location, schema)."""
    return Config.get_target()


def get_dsn() -> str:
    """The corpus location: a SQLite path or a PostgreSQL DSN."""
    return Config.get_target().location


class Config:
    """Configuration container."""

    _target: _Optional[_CorpusTarget] = None
    _api_url: _Optional[str] = None
    _mode: str = "auto"  # "auto", "db", or "http"

    @classmethod
    def get_target(cls) -> _CorpusTarget:
        if cls._target is None:
            cls._target = _resolve_target()
        return cls._target

    @classmethod
    def target_for(cls, location: str) -> _CorpusTarget:
        """Resolve an explicit path-or-DSN (schema still from config)."""
        return _resolve_target(location=location)

    @classmethod
    def set_target(cls, target: _CorpusTarget) -> None:
        cls._target = target
        cls._mode = "db"

    @classmethod
    def get_dsn(cls) -> str:
        return cls.get_target().location

    @classmethod
    def set_dsn(cls, dsn: str) -> None:
        """Point this process at an explicit corpus, and switch to db mode.

        Accepts a PostgreSQL DSN (``postgresql://...``, selects the
        postgresql backend) or a filesystem path (selects sqlite).
        """
        if not dsn or not str(dsn).strip():
            raise ValueError(
                "empty corpus location. Pass a SQLite file path or a "
                "PostgreSQL connection string, or leave it unset and let "
                "the config decide (OPENALEX_LOCAL_BACKEND etc.)."
            )
        cls.set_target(cls.target_for(str(dsn).strip()))

    @classmethod
    def get_api_url(cls) -> str:
        if cls._api_url:
            return cls._api_url
        return _os.environ.get(
            "OPENALEX_LOCAL_API_URL", f"http://localhost:{DEFAULT_PORT}"
        )

    @classmethod
    def set_api_url(cls, url: str) -> None:
        cls._api_url = url.rstrip("/")
        cls._mode = "http"

    @classmethod
    def set_mode(cls, mode: str) -> None:
        """Set mode explicitly: 'db', 'http', or 'auto'."""
        if mode not in ("auto", "db", "http"):
            raise ValueError(f"Invalid mode: {mode}. Use 'auto', 'db', or 'http'")
        cls._mode = mode

    @classmethod
    def get_mode(cls) -> str:
        """
        Get current mode.

        Returns:
            "db" if using direct database access
            "http" if using HTTP API
        """
        if cls._mode == "auto":
            # Check environment variable for explicit mode
            env_mode = _os.environ.get("OPENALEX_LOCAL_MODE", "").lower()
            if env_mode in ("http", "remote", "api"):
                return "http"
            if env_mode in ("db", "local"):
                return "db"

            # Check if API URL is set explicitly
            if cls._api_url or _os.environ.get("OPENALEX_LOCAL_API_URL"):
                return "http"

            # Check whether the corpus is actually reachable and populated.
            from .db import corpus_available

            return "db" if corpus_available() else "http"

        return cls._mode

    @classmethod
    def reset(cls) -> None:
        cls._target = None
        cls._api_url = None
        cls._mode = "auto"


# EOF
