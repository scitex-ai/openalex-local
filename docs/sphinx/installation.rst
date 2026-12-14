Installation
============

Requirements
------------

- Python 3.10+
- Nothing else for the default SQLite backend; PostgreSQL 13+ for the
  ``postgresql`` backend
- ~300 GB disk space for the full corpus

Install from PyPI
-----------------

.. code-block:: bash

   pip install openalex-local

With optional dependencies:

.. code-block:: bash

   # Server mode (FastAPI relay)
   pip install openalex-local[server]

   # MCP integration
   pip install openalex-local[mcp]

   # All features
   pip install openalex-local[all]

Install from Source
-------------------

.. code-block:: bash

   git clone https://github.com/ywatanabe1989/openalex-local
   cd openalex-local && pip install -e ".[all]"

Database Setup
--------------

Two storage backends: ``sqlite`` (default; one file at
``~/.scitex/openalex-local/runtime/openalex.db``) and ``postgresql`` (one
schema, default ``openalex``). Resolution, first match wins: explicit
value, environment (``OPENALEX_LOCAL_BACKEND``, ``OPENALEX_LOCAL_SQLITE_PATH``,
``OPENALEX_LOCAL_PG_DSN``, ``OPENALEX_LOCAL_PG_SCHEMA``),
``./.scitex/openalex-local/config.yaml``,
``~/.scitex/openalex-local/config.yaml``, default. ``postgresql`` has no
default DSN: without ``OPENALEX_LOCAL_PG_DSN`` / ``postgresql_dsn:`` every
command fails with ``MissingDsnError``, so the corpus (1 TB+) can never land
in a shared server by accident.

An existing 0.7.x SQLite file can be served as is (set
``OPENALEX_LOCAL_SQLITE_PATH``); the first ``db promote`` hard-links it to
``releases/_adopted-<mtime>/`` (same filesystem, no copy) and keeps it as the
rollback copy.

Build a release beside the served corpus and switch to it:

.. code-block:: bash

   openalex-local db download /data/openalex/snapshots/2026-10-14
   openalex-local db build    /data/openalex/snapshots/2026-10-14
   openalex-local db promote 2026-10-14 --yes
   openalex-local db rollback --yes   # back to the previous release

**Option 3: Build from Scratch**

Building the full database requires ~300 GB disk space:

.. code-block:: bash

   # Check system status
   make status

   # 1. Download OpenAlex Works snapshot (~300GB)
   make download-screen  # runs in background

   # 2. Build the corpus
   make build-db

   # 3. Build the full-text index
   make build-fts

HTTP Mode (No Local Database)
-----------------------------

Connect to a remote server instead of using a local database.

**On the server (with database):**

.. code-block:: bash

   openalex-local relay --port 31292

**On your machine:**

.. code-block:: bash

   # Option 1: SSH tunnel
   ssh -L 31292:127.0.0.1:31292 your-server

   # Option 2: Set environment variable
   export OPENALEX_LOCAL_API_URL=http://server-ip:31292
   export OPENALEX_LOCAL_MODE=http

The CLI and Python API work identically in both modes.

Verify Installation
-------------------

.. code-block:: bash

   # Check version
   openalex-local --version

   # Check status and configuration
   openalex-local status

Environment Variables
---------------------

.. list-table::
   :header-rows: 1
   :widths: 30 50 20

   * - Variable
     - Description
     - Default
   * - ``OPENALEX_LOCAL_BACKEND``
     - ``sqlite`` or ``postgresql``
     - ``sqlite``
   * - ``OPENALEX_LOCAL_SQLITE_PATH``
     - Served SQLite file
     - ``~/.scitex/openalex-local/runtime/openalex.db``
   * - ``OPENALEX_LOCAL_PG_DSN`` / ``OPENALEX_LOCAL_PG_SCHEMA``
     - PostgreSQL DSN and served schema
     - none (required for ``postgresql``) / ``openalex``
   * - ``OPENALEX_LOCAL_MODE``
     - Force mode: ``db`` or ``http``
     - Auto
   * - ``OPENALEX_LOCAL_API_URL``
     - API URL for HTTP mode
     - ``http://localhost:31292``
   * - ``OPENALEX_LOCAL_PORT``
     - Server port
     - ``31292``
   * - ``OPENALEX_LOCAL_HOST``
     - Server host
     - ``0.0.0.0``
