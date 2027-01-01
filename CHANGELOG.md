# Changelog

All notable changes to `openalex-local` are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versions follow [Semantic Versioning](https://semver.org/).

## [0.10.0] - 2027-01-02

- Fetch a small Gaia BH3 corpus from OpenAlex with `fetch-sample` and search
  it offline with `--db`. Python callers can use `fetch_sample()`.
- Full-text search results report the OpenAlex snapshot version, the last
  synced data date, and the newest publication date in the corpus.
- Opt in to a local JSON search record with Python's `record_path`
  or the CLI's `--record FILE`. It includes the database version, sync
  date, search time, entered expressions, and returned OpenAlex IDs.
  An active Clew session registers it as a run output. The HTTP server
  never writes search records.
- Search several expressions at once and merge the returned pages by
  OpenAlex ID. Use Python's `search_many()`, repeat `--also` at the CLI,
  or supply a list to the MCP `search` tool.

## [0.9.0] - 2026-12-31

- SQLite is the default. To use an existing file, set `OPENALEX_LOCAL_SQLITE_PATH`.
  PostgreSQL uses `OPENALEX_LOCAL_BACKEND=postgresql` and `OPENALEX_LOCAL_PG_DSN`.
  The HTTP health and info endpoints now report `backend` and `database`.
- Use `db download` and `db build` to stage a snapshot, then `db promote` or
  `db rollback` to switch corpora. In-place `db update` is PostgreSQL-only
  and preserves its checkpoint on failure. Async readers follow a promotion
  on their next query.
- Filter search and count by publication year. Use `find_by_title` or
  `GET /titles` for exact matches. Rebuild older corpora to enable indexed
  title lookup and rank exact matches first in search.
- HTTP batch lookups preserve all work fields. PostgreSQL reads use
  read-only transactions and leave pooled sessions reusable.
- The `download` extra provides the AWS CLI. Shell completion installs a
  drop-in file.
- Read the HTML documentation on Read the Docs. The distribution includes
  the skill guides.

## [0.7.9]

- Back-merge `main` into `develop` (reconcile divergence; keep `develop`'s
  source-fix #40, sphinx dedup #41, and the `10_quickstart` example +
  test).
- Standardize CI to the canonical SciTeX workflow set
  (`pytest-matrix`, `import-smoke`, `rtd-sphinx-build`,
  `<pkg>-quality-audit`, `newb-docs-quality`, `auto-merge-to-develop`);
  drop the legacy `CI` / `Tests` / `Docs` / `Newb` workflows.
- `v0.7.7` and `v0.7.8` tags were burned (publish/version mismatch);
  this is the next valid release.

## [0.7.5]

- Initial CHANGELOG entry — see git log for prior history.
