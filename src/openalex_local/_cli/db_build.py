#!/usr/bin/env python3
# File: src/openalex_local/_cli/db_build.py
"""`openalex-local db download | build | list | promote | rollback`.

Thin Click wrappers over :mod:`openalex_local._build`. The backend (sqlite
or postgresql) and the served location come from the package config; see
``openalex-local db list`` for what is served, previous and staged.

Every verb that writes refuses without ``--yes`` and has ``--dry-run``
(ecosystem doctrine §2): the primary caller is a timer, and a prompt in an
unattended run answers nothing.
"""

from __future__ import annotations

import json
import sys

import click

__all__ = ["build_cmd", "download_cmd", "list_cmd", "promote_cmd", "rollback_cmd"]


def _fail(exc: Exception) -> None:
    click.secho(f"Error: {exc}", fg="red", err=True)
    sys.exit(1)


def _emit(payload) -> None:
    click.echo(json.dumps(payload, indent=2))


def _refuse_without_yes(action: str, why: str) -> None:
    click.secho(
        f"Refusing to {action} without --yes/-y: {why} "
        "Run with --dry-run to see what would happen.",
        fg="red",
        err=True,
    )
    sys.exit(2)


@click.command("download")
@click.argument("dest", type=click.Path(file_okay=False))
@click.option("--dry-run", is_flag=True, help="Print the aws command only.")
def download_cmd(dest, dry_run):
    """Download the current works release (s3://openalex/data/jsonl/works/).

    \b
    Example:
      $ openalex-local db download /data/openalex/snapshots/2026-10-14
    """
    from .._build import download_release

    try:
        result = download_release(dest, dry_run=dry_run)
    except Exception as exc:
        _fail(exc)
    _emit(result)
    if result.get("problems"):
        sys.exit(1)


@click.command("build")
@click.argument("snapshot_dir", type=click.Path(exists=True, file_okay=False))
@click.option("--release", default=None, help="Snapshot date (default: manifest date).")
@click.option("--name", default=None, help="Build name (default: the release date).")
@click.option("--batch-size", default=5_000, show_default=True, type=int)
@click.option("--no-deleted-ids", is_flag=True, help="Do not apply deleted_ids.csv.gz.")
@click.option("--no-verify", is_flag=True, help="Skip the manifest size check.")
@click.option("--quiet", is_flag=True, help="Print only the final JSON summary.")
@click.option("--dry-run", is_flag=True, help="Show the plan; write nothing.")
@click.option("-y", "--yes", is_flag=True, help="Confirm the build (required).")
def build_cmd(
    snapshot_dir,
    release,
    name,
    batch_size,
    no_deleted_ids,
    no_verify,
    quiet,
    dry_run,
    yes,
):
    """Build a release into a NEW corpus beside the served one.

    Never writes the served corpus; resumable after a crash. Serve the
    result with `openalex-local db promote <name> --yes`.

    \b
    Example:
      $ openalex-local db build /data/openalex/snapshots/2026-10-14 --dry-run
      $ openalex-local db build /data/openalex/snapshots/2026-10-14 --yes
    """
    from .._build import build_release, plan_build

    if dry_run:
        try:
            _emit(plan_build(snapshot_dir, release=release, name=name))
        except Exception as exc:
            _fail(exc)
        return
    if not yes:
        _refuse_without_yes(
            "build", "a full release writes about 1.5 TB and runs for days."
        )
    try:
        summary = build_release(
            snapshot_dir,
            release=release,
            name=name,
            batch_size=batch_size,
            apply_deleted_ids=not no_deleted_ids,
            verify=not no_verify,
            progress=None if quiet else click.echo,
        )
    except Exception as exc:
        _fail(exc)
    _emit(summary)


@click.command("list")
@click.option("--json", "as_json", is_flag=True, help="Machine-readable output.")
def list_cmd(as_json):
    """List the served, previous and staged corpora.

    \b
    Example:
      $ openalex-local db list
    """
    from .._build import list_builds

    try:
        rows = list_builds()
    except Exception as exc:
        _fail(exc)
    if as_json:
        _emit(rows)
        return
    if not rows:
        click.echo("no corpus found (build one with `openalex-local db build`)")
    for row in rows:
        state = "complete" if row["complete"] else "INCOMPLETE"
        click.echo(
            f"{row['role']:<9} {row['name']:<24} release={row['release']} "
            f"works={row['total_works']} {state}  {row['location']}"
        )


@click.command("promote")
@click.argument("name")
@click.option(
    "--drop-previous", is_flag=True, help="Delete the corpus kept for rollback."
)
@click.option("--dry-run", is_flag=True, help="Show the corpora; change nothing.")
@click.option("-y", "--yes", is_flag=True, help="Confirm the switch (required).")
def promote_cmd(name, drop_previous, dry_run, yes):
    """Serve the completed build NAME; keep the current corpus for rollback.

    \b
    Example:
      $ openalex-local db promote 2026-10-14 --yes
    """
    from .._build import list_builds, promote

    if dry_run:
        try:
            _emit(
                {
                    "promote": name,
                    "drop_previous": drop_previous,
                    "corpora": list_builds(),
                }
            )
        except Exception as exc:
            _fail(exc)
        return
    if not yes:
        _refuse_without_yes(f"promote {name}", "it changes which corpus is served.")
    try:
        result = promote(name, drop_previous=drop_previous)
    except Exception as exc:
        _fail(exc)
    _emit(result)


@click.command("rollback")
@click.option("--dry-run", is_flag=True, help="Show what would be swapped.")
@click.option("-y", "--yes", is_flag=True, help="Confirm the switch (required).")
def rollback_cmd(dry_run, yes):
    """Serve the previous corpus again (the current one becomes previous).

    \b
    Example:
      $ openalex-local db rollback --yes
    """
    from .._build import list_builds, rollback

    if dry_run:
        try:
            rows = [r for r in list_builds() if r["role"] in ("served", "previous")]
        except Exception as exc:
            _fail(exc)
        _emit({"would_swap": rows})
        return
    if not yes:
        _refuse_without_yes("roll back", "it changes which corpus is served.")
    try:
        result = rollback()
    except Exception as exc:
        _fail(exc)
    _emit(result)


# EOF
