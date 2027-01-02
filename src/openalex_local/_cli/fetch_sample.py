"""Command to prepare a small OpenAlex corpus for offline search."""

import shlex
import warnings
from pathlib import Path

import click

from .._build.sample import (
    DB_FILENAME,
    PAPER_COUNT,
    SAMPLE_DATE,
    SAMPLE_QUERY,
    SOURCE,
    fetch_sample,
    require_empty_folder,
    sample_folder,
)


@click.command("fetch-sample")
@click.option(
    "--to",
    type=click.Path(file_okay=False, path_type=Path),
    help="Empty folder for the sample.",
)
@click.option("--yes", is_flag=True, help="Skip the download confirmation.")
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show the plan without contacting OpenAlex or writing files.",
)
def fetch_sample_cmd(to, yes, dry_run):
    """Download the Gaia BH3 reading list for offline search.

    \b
    Example:
      $ openalex-local fetch-sample --to gaia-sample
    """
    folder = sample_folder(to)
    click.echo(f"Source: OpenAlex API ({SOURCE})")
    click.echo(f"Gaia BH3 sample selected {SAMPLE_DATE}: {PAPER_COUNT} papers (CC0)")
    click.echo("Download: about 0.4 MB (maximum 1 MB).")
    click.echo(f"Folder: {folder}")
    next_command = (
        f"openalex-local --db {shlex.quote(str(folder / DB_FILENAME))} "
        f"search {shlex.quote(SAMPLE_QUERY)}"
    )
    try:
        require_empty_folder(folder)
        if dry_run:
            click.echo(f"After download: {next_command}")
            return
        if not yes:
            # audit-cli: interactive-ok — shared sample download requires one confirmation.
            click.confirm("Download and index the sample?", abort=True)
        with warnings.catch_warnings(record=True) as notices:
            path = fetch_sample(folder)
        for notice in notices:
            click.echo(str(notice.message), err=True)
    except (OSError, ValueError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"Sample ready: {path} ({path.stat().st_size / 1_000_000:.2f} MB)")
    click.echo(f"Try offline: {next_command}")
