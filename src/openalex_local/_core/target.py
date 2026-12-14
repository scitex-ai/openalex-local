#!/usr/bin/env python3
# File: src/openalex_local/_core/target.py
"""Which corpus this process serves: one resolver, two storage backends.

The corpus can live in either of two backends:

* ``sqlite`` (the DEFAULT) — one file. A single researcher can download a
  snapshot, build it and serve it with nothing else installed.
* ``postgresql`` — a schema in a PostgreSQL database. This is what SciTeX's
  own deployment uses (operator decision, 2026-12-14).

THE RESOLUTION ORDER, and the only one
--------------------------------------
Each setting is resolved independently, first match wins:

1. an explicit value (``configure(...)``, ``--db``/``--dsn`` flags);
2. the environment: ``OPENALEX_LOCAL_BACKEND``, ``OPENALEX_LOCAL_SQLITE_PATH``,
   ``OPENALEX_LOCAL_PG_DSN``, ``OPENALEX_LOCAL_PG_SCHEMA``;
3. the project config ``./.scitex/openalex-local/config.yaml``;
4. the user config ``$SCITEX_DIR/openalex-local/config.yaml``
   (``~/.scitex/openalex-local/config.yaml``);
5. the default: ``sqlite`` at ``<runtime>/openalex.db``. ``postgresql`` has
   NO default DSN: without one from steps 1-4 it raises
   :class:`MissingDsnError`. The corpus (1 TB+) must never land in the shared
   fleet store (``scitex_dev.store.host_store``) or any other server by
   default.

There is no search over candidate paths. 0.7.x tried four locations and
served whichever file existed; that is why it was removed in 0.8.0, and it
stays removed. The result names its own ``source`` so ``/info`` and
``/health`` can say which setting chose the corpus.

Config file keys (all optional)::

    backend: sqlite            # or: postgresql
    sqlite_path: /data/openalex/openalex.db
    postgresql_dsn: postgresql://reader@db-host:5432/scitex
    postgresql_schema: openalex
"""

from __future__ import annotations

import os as _os
import re as _re
from dataclasses import dataclass as _dataclass
from dataclasses import replace as _replace
from pathlib import Path as _Path
from typing import Any

__all__ = [
    "BACKENDS",
    "DEFAULT_BACKEND",
    "DEFAULT_PG_SCHEMA",
    "CorpusTarget",
    "MissingDsnError",
    "config_paths",
    "redact",
    "resolve_target",
]

SQLITE = "sqlite"
POSTGRESQL = "postgresql"
BACKENDS = (SQLITE, POSTGRESQL)
DEFAULT_BACKEND = SQLITE
DEFAULT_PG_SCHEMA = "openalex"

_ALIASES = {
    "sqlite": SQLITE,
    "sqlite3": SQLITE,
    "postgresql": POSTGRESQL,
    "postgres": POSTGRESQL,
    "pg": POSTGRESQL,
}
_POSTGRES_SCHEMES = ("postgresql://", "postgres://")
_SCHEMA_NAME = _re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
#: The served schema leaves room for the ``__previous`` / ``__b<release>``
#: suffixes within PostgreSQL's 63-character identifier limit.
MAX_SERVED_SCHEMA = 41

ENV_BACKEND = "OPENALEX_LOCAL_BACKEND"
ENV_SQLITE_PATH = "OPENALEX_LOCAL_SQLITE_PATH"
ENV_PG_DSN = "OPENALEX_LOCAL_PG_DSN"
ENV_PG_SCHEMA = "OPENALEX_LOCAL_PG_SCHEMA"


class MissingDsnError(ValueError):
    """``postgresql`` was selected but no DSN was configured anywhere."""


@_dataclass(frozen=True)
class CorpusTarget:
    """The resolved address of one corpus.

    ``location`` is a filesystem path for ``sqlite`` and a connection string
    for ``postgresql``. ``schema`` is the PostgreSQL schema that holds the
    tables (ignored for SQLite). ``source`` says which setting decided the
    backend, for diagnostics only.
    """

    backend: str
    location: str
    schema: str = DEFAULT_PG_SCHEMA
    source: str = "default"

    @property
    def is_sqlite(self) -> bool:
        return self.backend == SQLITE

    @property
    def is_postgresql(self) -> bool:
        return self.backend == POSTGRESQL

    def display(self) -> str:
        """The location with any password removed, safe to log or serve."""
        if self.is_postgresql:
            return f"{redact(self.location)} (schema {self.schema})"
        return self.location

    def with_schema(self, schema: str) -> CorpusTarget:
        return _replace(self, schema=validate_schema(schema))

    def with_location(self, location: str) -> CorpusTarget:
        return _replace(self, location=str(location))


def normalize_backend(name: str) -> str:
    """Canonical backend name, or ValueError naming the accepted ones."""
    key = str(name or "").strip().lower()
    if key not in _ALIASES:
        raise ValueError(
            f"unknown corpus backend {name!r}; use one of: {', '.join(BACKENDS)}"
        )
    return _ALIASES[key]


def validate_schema(name: str, max_len: int = 63) -> str:
    """A PostgreSQL schema name this package will interpolate into DDL.

    Schema names cannot be bound as parameters, so they are restricted to a
    plain lower-case identifier rather than quoted-and-hoped-for.
    """
    if not _SCHEMA_NAME.match(str(name or "")) or len(str(name)) > max_len:
        raise ValueError(
            f"invalid PostgreSQL schema name {name!r}: use lower-case letters, "
            "digits and underscores, starting with a letter or underscore, "
            f"at most {max_len} characters."
        )
    return str(name)


def redact(dsn: str) -> str:
    """Remove the password from a connection string."""
    text = str(dsn or "")
    text = _re.sub(r"(://[^:/@]+):[^@]*@", r"\1:***@", text)
    return _re.sub(r"(password=)\S+", r"\1***", text)


def looks_like_dsn(value: str) -> bool:
    return str(value or "").strip().lower().startswith(_POSTGRES_SCHEMES)


def _scitex_dir() -> _Path:
    return _Path(_os.environ.get("SCITEX_DIR", _Path.home() / ".scitex"))


def default_sqlite_path() -> _Path:
    """``<SCITEX_DIR>/openalex-local/runtime/openalex.db``."""
    return _scitex_dir() / "openalex-local" / "runtime" / "openalex.db"


def config_paths() -> tuple[_Path, _Path]:
    """(project config, user config), in priority order."""
    return (
        _Path.cwd() / ".scitex" / "openalex-local" / "config.yaml",
        _scitex_dir() / "openalex-local" / "config.yaml",
    )


def _load_yaml(path: _Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    import yaml

    with open(path, encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a mapping at the top level")
    return data


def _lookup(key: str, env: str, layers) -> tuple[str | None, str]:
    value = _os.environ.get(env)
    if value:
        return value, f"env {env}"
    for path, data in layers:
        if data.get(key) not in (None, ""):
            return str(data[key]), str(path)
    return None, "default"


def resolve_target(
    backend: str | None = None,
    location: str | None = None,
    schema: str | None = None,
) -> CorpusTarget:
    """Resolve the served corpus. Explicit arguments win over everything.

    A ``location`` that is a PostgreSQL DSN implies ``postgresql`` and any
    other ``location`` implies ``sqlite``, so ``configure(path_or_dsn)``
    needs no second argument.
    """
    layers = [(p, _load_yaml(p)) for p in config_paths()]

    if backend:
        name, source = normalize_backend(backend), "explicit"
    elif location:
        name = POSTGRESQL if looks_like_dsn(location) else SQLITE
        source = "explicit"
    else:
        raw, source = _lookup("backend", ENV_BACKEND, layers)
        name = normalize_backend(raw) if raw else DEFAULT_BACKEND

    schema_value = schema or _lookup("postgresql_schema", ENV_PG_SCHEMA, layers)[0]
    schema_value = validate_schema(
        schema_value or DEFAULT_PG_SCHEMA, max_len=MAX_SERVED_SCHEMA
    )

    if name == SQLITE:
        path = location or _lookup("sqlite_path", ENV_SQLITE_PATH, layers)[0]
        if path and looks_like_dsn(path):
            raise ValueError("the sqlite backend needs a file path, not a DSN")
        resolved = _Path(path).expanduser() if path else default_sqlite_path()
        return CorpusTarget(SQLITE, str(resolved), schema_value, source)

    dsn = location or _lookup("postgresql_dsn", ENV_PG_DSN, layers)[0]
    if not dsn:
        # NO FALLBACK. The corpus is 1 TB+; resolving to the fleet store (or
        # any other default server) would silently put it somewhere shared.
        raise MissingDsnError(
            "backend 'postgresql' needs an explicit DSN and none is configured. "
            f"Set {ENV_PG_DSN}=postgresql://user@host:5432/db, or "
            "`postgresql_dsn:` in ./.scitex/openalex-local/config.yaml or "
            "~/.scitex/openalex-local/config.yaml, or pass the DSN explicitly "
            f"(configure(dsn) / --dsn). The schema is {ENV_PG_SCHEMA} / "
            "`postgresql_schema:` (default 'openalex'). There is deliberately "
            "no default server: the corpus must never land in the shared "
            "fleet store by accident."
        )
    if not looks_like_dsn(dsn):
        raise ValueError(
            f"{redact(dsn)!r} is not a PostgreSQL DSN; it must start with "
            "'postgresql://' or 'postgres://'."
        )
    return CorpusTarget(POSTGRESQL, str(dsn).strip(), schema_value, source)


# EOF
