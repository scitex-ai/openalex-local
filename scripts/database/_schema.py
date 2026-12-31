#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# File: scripts/database/_schema.py
"""The PostgreSQL corpus schema — re-exported from the package.

Declared once, in :mod:`openalex_local._build.schema_postgres`, so the package
builder (``openalex-local db build``) and these scripts cannot disagree.
"""

from openalex_local._build.schema_postgres import *  # noqa: F401,F403
from openalex_local._build.schema_postgres import __all__  # noqa: F401

# EOF
