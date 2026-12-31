OpenAlex Local
==============

Local OpenAlex database with 284M+ scholarly works, abstracts, and full-text search.

.. note::
   **Built for the LLM era** - features that matter for AI research assistants:

   - **284M Works** - More coverage than CrossRef
   - **Abstracts** - ~45-60% availability for full-text search
   - **Concepts & Topics** - Built-in classification
   - **Author Disambiguation** - Linked to institutions
   - **Open Access Info** - OA status and URLs

Quick Example
-------------

.. code-block:: python

   from openalex_local import search, get, count

   # Full-text search (title + abstract)
   results = search("machine learning neural networks")
   for work in results:
       print(f"{work.title} ({work.year})")
       print(f"  Concepts: {[c['name'] for c in work.concepts]}")

   # Get by OpenAlex ID or DOI
   work = get("W2741809807")
   work = get("10.1038/nature12373")

   # Count matches
   n = count("CRISPR")

.. toctree::
   :maxdepth: 2
   :caption: Getting Started

   installation
   quickstart

.. toctree::
   :maxdepth: 2
   :caption: User Guide

   cli_reference
   http_api

.. toctree::
   :maxdepth: 2
   :caption: API Reference

   api/openalex_local

Indices and tables
==================

* :ref:`genindex`
* :ref:`modindex`
* :ref:`search`
