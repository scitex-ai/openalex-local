# Changelog

All notable changes to `openalex-local` are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

- `find_by_title(title)` and `GET /titles` return the works with exactly this
  title, without regard to case and punctuation, and a search lists such works
  first. A new column `works.title_hash` with an index serves both; a corpus
  built before it must be built again to use it. Until then `find_by_title`
  compares the hits of a text search, and searches keep the plain order.

- `search` and `count` take `year_from` and `year_to` (API, async API, HTTP
  `/works`, CLI `--year-from`/`--year-to`, MCP). A client asking an older server
  for a range of years gets a `ConnectionError`, not works of all years.

**Two storage backends: SQLite (default) and PostgreSQL.** Operator decision
2026-12-14: a single user runs one SQLite file; SciTeX's deployment uses
PostgreSQL. This reverses the 0.8.0 "PostgreSQL only" rule for the corpus.

- Backend switch: `OPENALEX_LOCAL_BACKEND=sqlite|postgresql` or `backend:` in
  `.scitex/openalex-local/config.yaml` (project, then `~/.scitex/...`).
  Default `sqlite` at `~/.scitex/openalex-local/runtime/openalex.db`
  (`OPENALEX_LOCAL_SQLITE_PATH` / `sqlite_path:`). PostgreSQL takes
  `OPENALEX_LOCAL_PG_DSN` (REQUIRED: no default server; without it every
  command fails with `MissingDsnError` naming the settings, so the 1 TB+
  corpus never lands in the fleet store by accident) and
  `OPENALEX_LOCAL_PG_SCHEMA` (default `openalex`). One resolver, no path
  search; `/info` and `/health` name the backend and location.
- Lookup, search, `/info`, `/health` and `info()` are written once over a
  small backend layer (`_core/backends/`). Search syntax is the same on both
  (web-search: words, `"phrases"`, `or`, `-exclude`); SQLite uses FTS5 with
  the 0.7.x `works_fts` layout, so a 0.7.x SQLite file is served unchanged.
- NEW `openalex-local db download | build | list | promote | rollback`
  (Python: `openalex_local._build`). A build always writes a NEW corpus
  (`releases/<release>/openalex.db` or schema `<schema>__b<release>`), never
  the served one; `promote` switches atomically (symlink `os.replace` or schema
  renames in one transaction) and keeps the previous corpus for `rollback`.
  A running relay follows a promote without a restart. On the first
  promote, a served SQLite path that is a regular file (0.7.x layout) is
  hard-linked to `releases/_adopted-<mtime>/` (no copy, same filesystem)
  and becomes the rollback copy.
- Build fixes: the snapshot path is the current `s3://openalex/data/jsonl/works/`
  (`data/works/` no longer exists; the download scripts are updated too);
  `deleted_ids.csv.gz` (merged/withdrawn works) is applied; the newest copy of
  a work wins when it appears in two partitions (0.7.x kept the oldest); the
  local copy is checked against `manifest.json` sizes before building.
- Build metadata moves back INSIDE each corpus (`_metadata`, the 0.7.x
  table): `release`, `last_sync_date`, `total_works`, `fts_total_indexed`,
  `deleted_ids_applied`, `build_started`, `build_completed`. `/info` reports
  them; a staged build carries its own. (0.8.0 kept them in a
  `scitex_dev.store.Store`, which cannot tell two builds apart.)
- `/info` and `/health` report `backend` and `database` (password redacted;
  0.8 returned the raw DSN) instead of `database_dsn`.
- `configure(path_or_dsn)` / `Config.set_dsn` accept a SQLite path again.
- `db update` (in-place delta) is PostgreSQL-only and refuses on sqlite;
  for a quarterly release use `db build` + `db promote`.
- `db update` no longer skips data after a failure. A failed S3 listing or
  download, an empty partition or a malformed record used to be logged while
  the update still reported success, and all but the listing failure moved
  the sync date forward, so the missing records were never fetched again. Now
  any of them fails the update and keeps the sync date.
- `db update` without a recorded sync date asks for `--since` instead of
  assuming the last 30 days, and keeps the sync date in the corpus named by
  `--dsn`.
- Over HTTP, `get_many`, `enrich` and `enrich_ids` return every field the
  server sends. They used to lose `issn`, `volume`, `issue`, `pages`,
  `concepts`, `topics` and `oa_url`, and reported `is_oa` as false.
- `db update` works from a wheel install (the updater is packaged), and takes
  `--snapshot-dir`.
- The PostgreSQL corpus now lives in schema `openalex` (was the DSN's
  default schema). `scripts/database/04`-`10` set `search_path` to it.
- New dependency: `pyyaml>=6.0` (config file).
- The PostgreSQL loader upserts row batches (safe if a work appears in two
  partitions). A COPY-based loader may be several times faster; to be
  measured on a full release before switching.

### Fixed

- Reading the PostgreSQL corpus leaves no setting on the session. `SET
  default_transaction_read_only` and `SET search_path` stayed on the server
  connection; behind a connection pool the next program got them, and its writes
  failed. Each read now runs in a read-only transaction of its own. Building and
  updating refuse the address of a pool, because they need one session.
- The release job runs on every runner. Before, it stopped on all runners outside the
  university cluster, because it made its scratch folder under `/data/gpfs`. It now
  uses the folder of the job and checks the image against its known digest.
- Running the tests no longer writes a `.pth` file into the site-packages of the
  environment. That file stayed there afterwards, and every start of Python printed
  an error where `coverage` was not installed. Child processes are now measured by
  coverage's own setting in `pyproject.toml`.

## [0.8.0]

**Breaking.** The corpus moved to PostgreSQL and the package-local database
layer is gone.

- The corpus lives in the fleet store. `scitex_dev.store.host_store` is the
  only thing that resolves its address; `SCITEX_STORE_DSN` moves it.
- `scitex-dev>=0.57.0` and `psycopg[binary]>=3.1` are HARD dependencies, not
  extras.
- REMOVED: `OPENALEX_LOCAL_DB` and the four-entry default path search. They
  were a second resolver, and it answered differently depending on the
  working directory the command ran from.
- REMOVED: `openalex_local._core.dsn` (which declared its own backend enum)
  and `openalex_local._core.paramstyle` (a placeholder translator that existed
  only for the migration).
- `configure(db_path)` is now `configure(dsn)` and refuses anything that is
  not a PostgreSQL connection string. `Config.get_db_path` / `set_db_path`
  become `Config.get_dsn` / `set_dsn`.
- `openalex-local db update --db PATH` is now `--dsn DSN`.
- `info()` reports `dsn` where it reported `db_path`; the HTTP `/info` and
  `/health` endpoints report `database_dsn` where they reported
  `database_path`.
- Full-text search is `works.search_vector` (a GIN-indexed `tsvector`) rather
  than a separate index table, and queries are parsed with
  `websearch_to_tsquery`. The hand-rolled query sanitiser is deleted: it
  existed to prevent an exception that can no longer occur, and it silently
  changed the meaning of any query containing a hyphen.
- Build counters (`total_works`, `fts_total_indexed`, `last_sync_date`) live
  in a `scitex_dev.store.Store` instead of a table inside the corpus, so a
  status call no longer has to open a 200 GB database to read a number.
- The corpus schema is declared once, in `scripts/database/_schema.py`. The
  test-corpus builder now uses it too — it previously declared different
  column names, so every database-touching test measured a schema no build
  step produced.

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
