#!/usr/bin/env python3
# File: src/openalex_local/_system_deps.py
"""System (apt) dependency declarations for openalex-local.

openalex-local is the single source of truth for the OS-level packages its
snapshot pipeline needs. They are published under the
``scitex_dev.system_deps`` entry-point group so scitex-dev's aggregator
(``scitex-dev ecosystem system-deps``) federates them into ONE apt set at
container-build time, instead of hardcoding apt lists in container
definitions.

apt requires root, so installation happens at IMAGE-BUILD time (a container
``%post`` / Dockerfile), never at agent boot (agents run rootless
``--userns``). Declarations live here; install is build-time.

The snapshot commands look up ``aws`` on the caller's ``PATH``. The apt
package makes it available to systemd and cron, which often run with a
restricted path. Installing ``openalex-local[download]`` provides the
command for users who run the pipeline inside a Python environment.
"""

from __future__ import annotations

import dataclasses

#: The declaring package name recorded on every SystemDepSpec.
PROVIDER = "openalex-local"


@dataclasses.dataclass(frozen=True)
class _Dep:
    """A keystone-independent apt declaration (so the CLI works even when an
    older scitex-dev without ``system_deps`` is installed)."""

    package: str
    purpose: str
    apt_repo: str | None = None


_APT_DEPS = [
    _Dep(
        "awscli",
        "aws s3 ls/sync against the public OpenAlex snapshot bucket; needed "
        "on the SYSTEM path because the update runs under systemd/cron, "
        "which do not see the venv's bin/",
    ),
]


def declarations() -> list[_Dep]:
    """Return openalex-local's raw apt declarations.

    Used by the leaf CLI so the listing renders without requiring the
    scitex-dev keystone to be importable.
    """
    return list(_APT_DEPS)


def provide():
    """Entry point for the ``scitex_dev.system_deps`` group.

    Maps this package's declarations onto scitex-dev's ``SystemDepSpec`` so the
    ecosystem aggregator can federate them. Imported lazily: only the
    aggregator (which runs with a keystone-capable scitex-dev) needs this call
    to succeed.
    """
    from scitex_dev.system_deps import SystemDepSpec

    return [
        SystemDepSpec(
            package=dep.package,
            purpose=dep.purpose,
            provider=PROVIDER,
            apt_repo=dep.apt_repo,
        )
        for dep in _APT_DEPS
    ]


# EOF
