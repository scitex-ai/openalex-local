---
description: |
  [TOPIC] Installation
  [DETAILS] pip install openalex-local. Pulls click only. Optional [server], [mcp], [download] (awscli for snapshot download) extras.
tags: [openalex-local-installation]
---

# Installation

## Standard

```bash
pip install openalex-local
```

Pulls `click>=8.0`. Downloading the OpenAlex snapshot from S3 needs the
`aws` CLI: `pip install 'openalex-local[download]'`. The 284M-row SQLite
database is fetched separately.

## Optional extras

| Extra | Purpose |
|---|---|
| `server` | FastAPI HTTP relay (`openalex-local relay`) |
| `mcp` | MCP server (`openalex-local mcp start`) |
| `dev` | Test + lint tooling |
| `docs` | Sphinx + RTD theme |
| `download` | `aws` CLI (awscli) for the S3 snapshot download |
| `all` | Everything above |

```bash
pip install 'openalex-local[server,mcp]'
```

## Verify

```bash
python -c "import openalex_local; print(openalex_local.__version__)"
openalex-local --version
openalex-local show-status
```

## Editable install (development)

```bash
git clone https://github.com/ywatanabe1989/openalex-local
cd openalex-local
pip install -e '.[dev]'
```

## DB vs HTTP mode

Two modes share the same Python + CLI surface:

- **DB mode** (default, if a local DB is found) — direct SQLite queries
- **HTTP mode** (`--http`) — talks to an `openalex-local relay` server

See [10_database-setup.md](10_database-setup.md) for snapshot setup.
