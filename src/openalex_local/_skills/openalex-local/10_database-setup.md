---
description: |
  [TOPIC] Database Setup
  [DETAILS] Storage backends (SQLite default, PostgreSQL), the backend config switch, building a release side by side, promote/rollback, /info freshness, access modes.
tags: [openalex-local-database-setup, openalex-local]
---


# Database Setup and Architecture

The corpus is stored in one of two backends:

| Backend | Default? | Where the corpus lives | Typical use |
|---------|----------|------------------------|-------------|
| `sqlite` | yes | one file, `~/.scitex/openalex-local/runtime/openalex.db` | a single researcher |
| `postgresql` | no | one schema (`openalex`) in a PostgreSQL database | SciTeX's own deployment, shared servers |

Lookup, search, `/info` and `/health` behave the same on both. Both are built
from the same snapshot by the same parser and hold the same rows.

## Choosing the backend

First match wins: explicit (`configure(...)`, `--dsn`) > environment >
`./.scitex/openalex-local/config.yaml` > `~/.scitex/openalex-local/config.yaml`
> default (`sqlite`).

```yaml
# .scitex/openalex-local/config.yaml
backend: postgresql            # or sqlite (default)
sqlite_path: /data/openalex/openalex.db
postgresql_dsn: postgresql://reader@db-host:5432/scitex
postgresql_schema: openalex
```

| Variable | Purpose | Example |
|----------|---------|---------|
| `OPENALEX_LOCAL_BACKEND` | `sqlite` or `postgresql` | `postgresql` |
| `OPENALEX_LOCAL_SQLITE_PATH` | served SQLite path | `/data/openalex/openalex.db` |
| `OPENALEX_LOCAL_PG_DSN` | PostgreSQL DSN. REQUIRED for `postgresql`: there is no default server, and without it every command fails with `MissingDsnError` naming these settings. The corpus (1 TB+) must never land in the shared fleet store by accident. | `postgresql://reader@db-host:5432/scitex` |
| `OPENALEX_LOCAL_PG_SCHEMA` | served schema | `openalex` |
| `OPENALEX_LOCAL_API_URL` | HTTP relay URL | `http://localhost:31292` |
| `OPENALEX_LOCAL_MODE` | force `db`, `http` or `auto` | `http` |

## A release: download, build beside, promote

OpenAlex publishes the works snapshot quarterly (second Wednesday of January,
April, July, October) and rewrites most records each time, so each release is
a full build. A build NEVER touches the served corpus.

```bash
openalex-local db download /data/openalex/snapshots/2026-10-14   # ~675 GB, s3://openalex/data/jsonl/works/
openalex-local db build    /data/openalex/snapshots/2026-10-14   # resumable
openalex-local db list                                          # served / previous / builds
openalex-local db promote 2026-10-14 --yes                      # atomic switch
openalex-local db rollback --yes                                # switch back
```

`db build`:

- checks every file against `manifest.json` sizes (refuses a partial download);
- loads partitions oldest first and upserts on `openalex_id`, so the newest copy of a work wins;
- deletes the ids in `deleted_ids.csv.gz` (merged or withdrawn works);
- builds the indexes and the full-text index, then records `release`, `last_sync_date`, `total_works`, `fts_total_indexed`, `deleted_ids_applied`, `build_started`, `build_completed` in the build's own `_metadata` table.

Where builds go:

| | SQLite | PostgreSQL |
|---|---|---|
| build `2026-10-14` | `<dir>/releases/2026-10-14/openalex.db` | schema `openalex__b20261014` |
| served | `<dir>/openalex.db` (relative symlink) | schema `openalex` |
| previous (rollback) | `<dir>/openalex.db.previous` | schema `openalex__previous` |
| switch | `os.replace` of the symlink | schema renames in one transaction |

Moving an existing 0.7.x deployment: point `OPENALEX_LOCAL_SQLITE_PATH` at
the file it already serves. That file keeps serving unchanged. On the first
`db promote`, it is hard-linked (no copy; the build must be on the same
filesystem) to `releases/_adopted-<mtime>/openalex.db`, the served path
becomes a symlink to the new build, and the adopted file is the rollback
copy (`db rollback` returns to it).

One previous corpus is kept. A second promote refuses unless `--drop-previous`
(which deletes that oldest corpus). A running relay follows a promote without a
restart. On first promote, a served SQLite path that is a regular file (0.7.x
layout) is hard-linked to `releases/_adopted-<date>/` and kept as previous.

Python: `from openalex_local._build import download_release, build_release, promote, rollback, list_builds`.

## Freshness: `/info`

```json
{"backend": "sqlite", "release": "2026-10-14", "last_sync_date": "2026-10-14",
 "build_completed": "2026-12-20T03:10:00Z", "total_works": 464000000,
 "fts_indexed": 464000000, "deleted_ids_applied": 1234567, "database": "/data/openalex/openalex.db"}
```

Counts are read from `_metadata`, never `COUNT(*)`. `/health` reports
`status`, `backend`, `database` and whether `works` answers. Passwords are
never shown.

## PostgreSQL-only extras

Sources, citations and impact-factor tables (`scripts/database/04`-`09`) and
the in-place delta update (`openalex-local db update`) run on the
`postgresql` backend only, against `OPENALEX_LOCAL_PG_SCHEMA`.

## Incremental updates (PostgreSQL only)

`db update` downloads the works partitions newer than the corpus's
`last_sync_date` and upserts them in place. It needs the `aws` command
(`pip install 'openalex-local[download]'`). Point the snapshot directory at a
volume with room for the compressed files.

```bash
openalex-local db update --snapshot-dir /data/openalex/works --dry-run
openalex-local db update --snapshot-dir /data/openalex/works --yes
```

If the corpus has no recorded sync date, supply `--since YYYY-MM-DD` with the
last date already included in it. A failed listing, download or ingest exits
non-zero and leaves the sync date at its prior value; rerunning is safe, since
rows are upserted. With `--dsn`, the sync date is read from and written to that
corpus.

## Access modes

```bash
# Direct (db mode): uses the configured backend
openalex-local search "CRISPR"

# HTTP relay
openalex-local relay --host 0.0.0.0 --port 31292      # on the corpus host
export OPENALEX_LOCAL_MODE=http OPENALEX_LOCAL_API_URL=http://server:31292
```
