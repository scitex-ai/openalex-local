"""Download a small, fixed OpenAlex reading list into a standalone SQLite corpus."""

from __future__ import annotations

import json
import os
import sqlite3
import warnings
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode
from urllib.request import urlopen

from .._core.state import LATEST_PUBLICATION_SQL
from .._core.target import CorpusTarget, default_sqlite_path
from .._core.title_key import TITLE_HASH_VERSION
from .parse import parse_work
from .writers import open_writer

__all__ = ["fetch_sample"]

SAMPLE_DATE = "2027-01-02"
SOURCE = "https://api.openalex.org/works"
MAX_DOWNLOAD_BYTES = 1_000_000
SAMPLE_QUERY = "Gaia black hole"
SAMPLE_RELEASE = f"gaia-bh3-{SAMPLE_DATE}"
DB_FILENAME = "openalex.db"

# Fixed membership and the OpenAlex update date of each entry when selected.
_DOIS = {
    "10.1051/0004-6361/202449763": "2026-12-31",
    "10.3847/1538-4357/adbbcd": "2026-12-18",
    "10.1051/0004-6361/202450531": "2026-12-30",
    "10.1051/0004-6361/202450460": "2026-12-26",
    "10.3847/1538-4357/ad6f96": "2026-12-18",
    "10.1051/0004-6361/202450425": "2026-12-26",
    "10.1051/0004-6361/202453535": "2026-12-29",
    "10.3847/2041-8213/aa97d5": "2026-12-26",
    "10.1093/mnras/stx1410": "2026-12-23",
    "10.3847/1538-4357/aac5ec": "2026-12-30",
}
PAPER_COUNT = len(_DOIS)
_FIELDS = (
    "id,doi,title,publication_date,publication_year,abstract_inverted_index,"
    "authorships,primary_location,cited_by_count,type,language,biblio,open_access,"
    "updated_date"
)


def sample_folder(to: str | Path | None) -> Path:
    """Resolve the dedicated sample directory, separate from the served corpus."""
    if to is None:
        return default_sqlite_path().parent / "samples" / SAMPLE_RELEASE
    return Path(os.path.abspath(Path(to).expanduser()))


def require_empty_folder(folder: Path) -> None:
    """Refuse files, links, and directories already containing anything."""
    if folder.is_symlink() or (
        folder.exists() and (not folder.is_dir() or any(folder.iterdir()))
    ):
        raise FileExistsError(f"Sample destination is not an empty folder: {folder}")


def _download(source: str) -> tuple[list[dict], bool]:
    params = urlencode(
        {
            "filter": "doi:" + "|".join(_DOIS),
            "per_page": PAPER_COUNT,
            "select": _FIELDS,
        }
    )
    with urlopen(f"{source}?{params}", timeout=20) as response:
        body = response.read(MAX_DOWNLOAD_BYTES + 1)
    if len(body) > MAX_DOWNLOAD_BYTES:
        raise ValueError("OpenAlex returned more than the 1 MB sample download limit.")
    results = json.loads(body)["results"]
    works = {
        row["doi"].removeprefix("https://doi.org/").lower(): row
        for row in results
        if row.get("doi")
    }
    missing = _DOIS.keys() - works.keys()
    if missing:
        raise ValueError(
            f"OpenAlex is missing sample DOIs: {', '.join(sorted(missing))}"
        )
    if len(results) != PAPER_COUNT or works.keys() != _DOIS.keys():
        raise ValueError("OpenAlex returned an unexpected set of sample papers.")
    changed = any(
        works[doi]["updated_date"][:10] != expected for doi, expected in _DOIS.items()
    )
    return [works[doi] for doi in _DOIS], changed


def _build(path: Path, rows: list[dict]) -> None:
    records = [parse_work(row) for row in rows]
    for record in records:
        if not all(record[field] for field in ("title", "year", "source", "abstract")):
            raise ValueError(
                f"OpenAlex returned incomplete sample metadata for DOI {record['doi']}."
            )
    writer = open_writer(CorpusTarget("sqlite", str(path)))
    try:
        writer.write_file("openalex-api", records, PAPER_COUNT)
        counts = writer.finish()
        if counts != {"total_works": PAPER_COUNT, "fts_total_indexed": PAPER_COUNT}:
            raise ValueError("The sample does not have one indexed record per DOI.")
        newest = writer.conn.execute(LATEST_PUBLICATION_SQL).fetchone()["newest"]
        now = datetime.now(timezone.utc)
        writer.write_meta(
            {
                **counts,
                "release": SAMPLE_RELEASE,
                "last_sync_date": now.date().isoformat(),
                "newest_publication_date": newest or "",
                "build_completed": now.isoformat(),
                "title_hash_version": TITLE_HASH_VERSION,
            }
        )
        writer.seal()
    finally:
        writer.close()


def fetch_sample(to: str | Path | None = None) -> Path:
    """Fetch the OpenAlex Gaia BH3 sample (CC0) and return its SQLite file.

    Calling this function requests the download. The destination must be an
    empty or absent directory. The returned file works with
    `openalex_local.configure(str(path))` and normal offline search.
    """
    return _fetch_sample(sample_folder(to), SOURCE)


def _fetch_sample(folder: Path, source: str) -> Path:
    require_empty_folder(folder)
    try:
        rows, changed = _download(source)
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("OpenAlex returned an invalid sample response.") from exc
    if changed:
        warnings.warn(
            f"OpenAlex has updated sample records since {SAMPLE_DATE}; using current metadata.",
            stacklevel=2,
        )

    folder.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".openalex-sample-", dir=folder.parent) as stage:
        staged = Path(stage) / DB_FILENAME
        try:
            _build(staged, rows)
        except sqlite3.Error as exc:
            raise ValueError(f"Could not index the OpenAlex sample: {exc}") from exc
        require_empty_folder(folder)
        folder.mkdir(exist_ok=True)
        destination = folder / DB_FILENAME
        os.link(staged, destination)
    return destination
