Quickstart
==========

Python API
----------

Basic Search
^^^^^^^^^^^^

.. code-block:: python

   from openalex_local import search, get, count, info

   # Check database status
   db = info()
   print(f"Works: {db['work_count']:,}")

   # Full-text search
   results = search("machine learning", limit=10)
   print(f"Found {results.total:,} matches in {results.elapsed_ms:.1f}ms")

   for work in results:
       print(f"- {work.title} ({work.year})")

Corpus dates
^^^^^^^^^^^^

Every full-text search result includes three dates, even if the query
finds no matches.

- ``database_version`` is the release date of the OpenAlex snapshot used
  to build the corpus.
- ``last_sync_date`` is the newest OpenAlex data date synced into that
  corpus. An incremental update can move it past the snapshot date.
- ``newest_publication_date`` is the latest publication date recorded
  across the whole corpus, including papers outside the current search.

Missing dates are returned as ``None`` in Python and ``null`` in JSON.

Search several expressions
^^^^^^^^^^^^^^^^^^^^^^^^^^

.. code-block:: python

   from openalex_local import search_many

   results = search_many(
       ["marine heatwaves", "ocean warming"],
       limit=20,
       year_from=2020,
   )
   print(f"Returned {results.total} distinct papers")

Each expression uses the same filters. The limit and offset apply
separately to each expression. The merged list follows the order of
the supplied expressions and keeps a paper only on its first appearance.
The total counts the distinct papers returned from those pages. For an
async call, use ``await aio.search_many(queries, merge=True)``.

Trace a search
^^^^^^^^^^^^^^

Search recording is off by default. Pass ``record_path`` to ``search()``
or ``search_many()``, or use ``openalex-local search QUERY --record FILE``.
Choose a new file in an existing directory. Python returns the path in
``results.trace_path``. The file contains the OpenAlex snapshot version,
sync date, UTC search time, and returned paper IDs. It includes the
search expressions exactly as entered because you requested a record.
The package adds no machine names or filesystem paths to the JSON.
With an HTTP relay, only the calling machine can write the record.

With Clew installed and its store configured, run the search in a Clew
session to trace the record back to that session.

.. code-block:: python

   import scitex_clew as clew
   from openalex_local import search

   with clew.session():
       results = search("marine heatwaves", limit=10, record_path="heatwaves.json")

   print(clew.chain(results.trace_path))

Get by ID or DOI
^^^^^^^^^^^^^^^^

.. code-block:: python

   # By OpenAlex ID
   work = get("W2741809807")

   # By DOI
   work = get("10.1038/nature12373")

   if work:
       print(f"Title: {work.title}")
       print(f"Authors: {', '.join(work.authors)}")
       print(f"Abstract: {work.abstract[:200]}...")
       print(f"Concepts: {[c['name'] for c in work.concepts]}")

Work Attributes
^^^^^^^^^^^^^^^

The ``Work`` object has these attributes:

- ``openalex_id`` - OpenAlex ID (e.g., W2741809807)
- ``doi`` - Digital Object Identifier
- ``title`` - Work title
- ``abstract`` - Abstract text
- ``authors`` - List of author names
- ``year`` - Publication year
- ``source`` - Journal/venue name
- ``cited_by_count`` - Number of citations
- ``concepts`` - OpenAlex concepts with scores
- ``topics`` - OpenAlex topics
- ``is_oa`` - Open access status
- ``oa_url`` - Open access URL

Configuration
^^^^^^^^^^^^^

.. code-block:: python

   from openalex_local import configure, get_mode

   # Point at a corpus other than this host's
   configure("postgresql://reader@host:55432/scitex")

   # Check current mode
   print(get_mode())  # "db" or "http"

See :doc:`http_api` to connect to a relay.

CLI Usage
---------

.. code-block:: bash

   # Search
   openalex-local search "CRISPR genome editing" -n 5

   # Get by ID
   openalex-local search-by-doi W2741809807
   openalex-local search-by-doi 10.1038/nature12373

   # Show abstracts
   openalex-local search "neural networks" -a

   # JSON output
   openalex-local search "machine learning" --json

   # Status
   openalex-local status

MCP Integration
---------------

For Claude Desktop or other MCP clients:

.. code-block:: json

   {
     "mcpServers": {
       "openalex-local": {
         "command": "openalex-local",
         "args": ["mcp", "start"],
         "env": {
           "OPENALEX_LOCAL_BACKEND": "postgresql",
           "OPENALEX_LOCAL_PG_DSN": "postgresql://user@host:5432/openalex"
         }
       }
     }
   }

Available MCP tools:

- ``search`` - Full-text search. Pass one expression or a list in
  ``query`` to merge the results by OpenAlex ID.
- ``search_by_id`` - Get work by ID or DOI
- ``status`` - Database statistics
- ``enrich_ids`` - Batch lookup
