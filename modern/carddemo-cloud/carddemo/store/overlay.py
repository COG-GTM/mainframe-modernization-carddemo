from __future__ import annotations

from decimal import Decimal

from .base import DocumentStore, DuplicateKey, NotFound, add_deltas
from .memory import MemoryStore

_TOMBSTONE = {"__deleted__": True}


class OverlayStore(DocumentStore):
    """Copy-on-write shadow over ``base``: reads see base + overlay, writes land only
    in the overlay. Used for dual-run/shadow mode so live documents never change."""

    def __init__(self, base: DocumentStore, overlay: DocumentStore | None = None):
        self.base = base
        self.collation = base.collation
        self.overlay = overlay or MemoryStore(base.collation)

    def get(self, coll, key):
        doc = self.overlay.get(coll, key)
        if doc is not None:
            return None if doc.get("__deleted__") else doc
        return self.base.get(coll, key)

    def _put(self, coll, key, doc):
        base = self.base.get(coll, key)
        if doc == base or (base is None and doc.get("__deleted__")):  # back to the base state
            if self.overlay.get(coll, key) is not None:
                self.overlay.delete(coll, key)
        elif self.overlay.get(coll, key) is None:
            self.overlay.insert(coll, key, doc)
        else:
            self.overlay.replace(coll, key, doc)

    def insert(self, coll, key, doc):
        with self.overlay.lock(coll, key):
            if self.get(coll, key) is not None:
                raise DuplicateKey(key)
            self._put(coll, key, doc)

    def replace(self, coll, key, doc):
        with self.overlay.lock(coll, key):
            if self.get(coll, key) is None:
                raise NotFound(key)
            self._put(coll, key, doc)

    def delete(self, coll, key):
        with self.overlay.lock(coll, key):
            if self.get(coll, key) is None:
                raise NotFound(key)
            self._put(coll, key, dict(_TOMBSTONE))

    def keys(self, coll):
        merged = set(self.base.keys(coll)) | set(self.overlay.keys(coll))
        live = [k for k in merged if self.get(coll, k) is not None]
        return sorted(live, key=self.collation.sort_key)

    def lock(self, coll, key):
        return self.overlay.lock(coll, key)

    def increment(self, coll, key, deltas: dict[str, Decimal], create=None, sets=None, digits=None):
        with self.overlay.lock(coll, key):
            current = self.get(coll, key)
            if current is None:
                if create is None:
                    raise NotFound(key)
                current = create
            updated = add_deltas(current, deltas, sets, digits)
            self._put(coll, key, updated)
            return updated

    def claim(self, scope, key, info):
        if key in self.base.claims(scope):
            return False
        return self.overlay.claim(scope, key, info)

    def settle(self, scope, key, status, info=None):
        self.overlay.settle(scope, key, status, info)

    def release(self, scope, key):
        self.overlay.release(scope, key)

    def claims(self, scope):
        return self.overlay.claims(scope)

    def changes(self) -> dict[str, dict[str, dict | None]]:
        """Documents the shadow run would have written (None = deleted)."""
        out: dict[str, dict[str, dict | None]] = {}
        for coll in getattr(self.overlay, "_docs", {}):
            for k in self.overlay.keys(coll):
                d = self.overlay.get(coll, k)
                out.setdefault(coll, {})[k] = None if d and d.get("__deleted__") else d
        return out
