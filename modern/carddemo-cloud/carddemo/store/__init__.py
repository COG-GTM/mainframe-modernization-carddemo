"""Document store: one collection per VSAM cluster, documents keyed by the record key.

Adapters: ``MemoryStore`` (tests), ``SqliteStore`` (durable, single node) and
``OverlayStore`` (copy-on-write shadow over any base store; never mutates the base).
Keys are compared with a configurable collation so browse order can follow either
z/OS (EBCDIC, the production system) or GnuCOBOL (ASCII, the parity oracle).
"""

from __future__ import annotations

from .base import Collation, DocumentStore, DuplicateKey, NotFound
from .memory import MemoryStore
from .overlay import OverlayStore
from .sqlite import SqliteStore

__all__ = [
    "Collation",
    "DocumentStore",
    "DuplicateKey",
    "NotFound",
    "MemoryStore",
    "OverlayStore",
    "SqliteStore",
]
