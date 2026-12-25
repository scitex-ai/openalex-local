#!/usr/bin/env python3
# File: src/openalex_local/_core/title_key.py
"""When two titles are the same: without case, punctuation and spacing.

Computed here, not in SQL, so that both backends and every database locale
agree. ``works.title_hash`` stores the hash; an index on it finds a title.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata

__all__ = ["TITLE_HASH_VERSION", "title_hash", "title_key"]

#: Change this whenever :func:`title_key` or :func:`title_hash` changes. A
#: corpus records the version it was built with, and its hashes are used only
#: when that is the version of the code that reads it.
TITLE_HASH_VERSION = "1"


def title_key(title: str | None) -> str:
    """``title`` in one case, with one space for each run of other signs."""
    text = unicodedata.normalize("NFKC", title or "").casefold()
    return " ".join(re.sub(r"[\W_]+", " ", text).split())


def title_hash(title: str | None) -> int | None:
    """A signed 64-bit hash of the key; ``None`` for a title without letters."""
    key = title_key(title)
    if not key:
        return None
    digest = hashlib.blake2b(key.encode("utf-8", "surrogatepass"), digest_size=8)
    return int.from_bytes(digest.digest(), "big", signed=True)


# EOF
