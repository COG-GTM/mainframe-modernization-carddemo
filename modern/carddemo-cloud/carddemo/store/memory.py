from __future__ import annotations

import bisect
import contextlib
import copy
import threading
from collections import defaultdict
from decimal import Decimal

from .base import Collation, DocumentStore, DuplicateKey, NotFound, add_deltas


class MemoryStore(DocumentStore):
    def __init__(self, collation: Collation = Collation.EBCDIC):
        self.collation = collation
        self._docs: dict[str, dict[str, dict]] = defaultdict(dict)
        self._order: dict[str, list[tuple[bytes, str]]] = defaultdict(list)
        self._claims: dict[str, dict[str, dict]] = defaultdict(dict)
        self._mutex = threading.RLock()
        self._locks: dict[tuple[str, str], threading.RLock] = defaultdict(threading.RLock)

    def get(self, coll, key):
        with self._mutex:
            doc = self._docs[coll].get(key)
            return copy.deepcopy(doc) if doc is not None else None

    def insert(self, coll, key, doc):
        with self._mutex:
            if key in self._docs[coll]:
                raise DuplicateKey(key)
            self._docs[coll][key] = copy.deepcopy(doc)
            bisect.insort(self._order[coll], (self.collation.sort_key(key), key))

    def replace(self, coll, key, doc):
        with self._mutex:
            if key not in self._docs[coll]:
                raise NotFound(key)
            self._docs[coll][key] = copy.deepcopy(doc)

    def delete(self, coll, key):
        with self._mutex:
            if key not in self._docs[coll]:
                raise NotFound(key)
            del self._docs[coll][key]
            self._order[coll].remove((self.collation.sort_key(key), key))

    def keys(self, coll):
        with self._mutex:
            return [k for _, k in self._order[coll]]

    @contextlib.contextmanager
    def lock(self, coll, key):
        with self._mutex:
            lk = self._locks[(coll, key)]
        with lk:
            yield

    def increment(self, coll, key, deltas: dict[str, Decimal], create=None, sets=None, digits=None):
        with self._mutex:
            current = self._docs[coll].get(key)
            if current is None:
                if create is None:
                    raise NotFound(key)
                current = create
                bisect.insort(self._order[coll], (self.collation.sort_key(key), key))
            updated = add_deltas(current, deltas, sets, digits)
            self._docs[coll][key] = updated
            return copy.deepcopy(updated)

    def claim(self, scope, key, info):
        with self._mutex:
            if key in self._claims[scope]:
                return False
            self._claims[scope][key] = {"status": "pending", **info}
            return True

    def settle(self, scope, key, status, info=None):
        with self._mutex:
            self._claims[scope][key] = {
                **self._claims[scope].get(key, {}),
                **(info or {}),
                "status": status,
            }

    def release(self, scope, key):
        with self._mutex:
            self._claims[scope].pop(key, None)

    def claims(self, scope):
        with self._mutex:
            return copy.deepcopy(self._claims[scope])
