---
description: |
  [TOPIC] Search Syntax
  [DETAILS] operators, phrases, filters.
tags: [openalex-local-search-syntax, openalex-local]
---


# Search Syntax

Full-text search over titles and abstracts, with the syntax web search
engines use, on both backends: PostgreSQL parses it with
`websearch_to_tsquery`; SQLite translates it to an FTS5 query. PostgreSQL
drops English stop words ("the", "of"); SQLite does not.

```python
# Simple terms
search("neural network")

# Phrase match
search('"deep learning"')

# Boolean operators
search("EEG epilepsy")        # both terms
search("fMRI or PET")
search("CRISPR -bacteria")    # leading - excludes
```

## Async API

```python
from openalex_local import aio

async def main():
    results = await aio.search("machine learning")
    counts = await aio.count_many(["CRISPR", "neural network"])
```

## Caching

```python
from openalex_local import cache
# Cache search results for repeated queries
cached = cache.search("frequently searched term")
```
