from __future__ import annotations

import contextlib
import json
import sqlite3
import threading
from decimal import Decimal

from .base import Collation, DocumentStore, DuplicateKey, NotFound, add_deltas

_SCHEMA = """
CREATE TABLE IF NOT EXISTS docs (coll TEXT, k TEXT, sk BLOB, doc TEXT, PRIMARY KEY (coll, k));
CREATE INDEX IF NOT EXISTS docs_order ON docs (coll, sk);
CREATE TABLE IF NOT EXISTS claims (scope TEXT, k TEXT, info TEXT, PRIMARY KEY (scope, k));
"""


class SqliteStore(DocumentStore):
    """Durable adapter. Every mutation is one transaction; ``increment`` runs under
    ``BEGIN IMMEDIATE`` so concurrent writers serialise on the database lock."""

    def __init__(self, path: str, collation: Collation = Collation.EBCDIC):
        self.collation = collation
        self.path = path
        self._local = threading.local()
        self._locks: dict[tuple[str, str], threading.RLock] = {}
        self._mutex = threading.Lock()
        self._db().executescript(_SCHEMA)  # executescript commits on its own

    def _db(self) -> sqlite3.Connection:
        db = getattr(self._local, "db", None)
        if db is None:
            db = sqlite3.connect(
                self.path, timeout=30, isolation_level=None, check_same_thread=False
            )
            db.execute("PRAGMA journal_mode=WAL")
            self._local.db = db
        return db

    @contextlib.contextmanager
    def _tx(self):
        db = self._db()
        db.execute("BEGIN IMMEDIATE")
        try:
            yield db
        except BaseException:
            db.execute("ROLLBACK")
            raise
        db.execute("COMMIT")

    def get(self, coll, key):
        row = (
            self._db().execute("SELECT doc FROM docs WHERE coll=? AND k=?", (coll, key)).fetchone()
        )
        return json.loads(row[0]) if row else None

    def insert(self, coll, key, doc):
        try:
            with self._tx() as db:
                db.execute(
                    "INSERT INTO docs VALUES (?,?,?,?)",
                    (coll, key, self.collation.sort_key(key), json.dumps(doc)),
                )
        except sqlite3.IntegrityError:
            raise DuplicateKey(key) from None

    def replace(self, coll, key, doc):
        with self._tx() as db:
            if (
                db.execute(
                    "UPDATE docs SET doc=? WHERE coll=? AND k=?", (json.dumps(doc), coll, key)
                ).rowcount
                == 0
            ):
                raise NotFound(key)

    def delete(self, coll, key):
        with self._tx() as db:
            if db.execute("DELETE FROM docs WHERE coll=? AND k=?", (coll, key)).rowcount == 0:
                raise NotFound(key)

    def keys(self, coll):
        return [
            r[0] for r in self._db().execute("SELECT k FROM docs WHERE coll=? ORDER BY sk", (coll,))
        ]

    @contextlib.contextmanager
    def lock(self, coll, key):
        with self._mutex:
            lk = self._locks.setdefault((coll, key), threading.RLock())
        with lk:
            yield

    def increment(self, coll, key, deltas: dict[str, Decimal], create=None, sets=None, digits=None):
        with self._tx() as db:
            row = db.execute("SELECT doc FROM docs WHERE coll=? AND k=?", (coll, key)).fetchone()
            if row is None:
                if create is None:
                    raise NotFound(key)
                updated = add_deltas(create, deltas, sets, digits)
                db.execute(
                    "INSERT INTO docs VALUES (?,?,?,?)",
                    (coll, key, self.collation.sort_key(key), json.dumps(updated)),
                )
            else:
                updated = add_deltas(json.loads(row[0]), deltas, sets, digits)
                db.execute(
                    "UPDATE docs SET doc=? WHERE coll=? AND k=?", (json.dumps(updated), coll, key)
                )
            return updated

    def claim(self, scope, key, info):
        try:
            with self._tx() as db:
                db.execute(
                    "INSERT INTO claims VALUES (?,?,?)",
                    (scope, key, json.dumps({"status": "pending", **info})),
                )
            return True
        except sqlite3.IntegrityError:
            return False

    def settle(self, scope, key, status, info=None):
        with self._tx() as db:
            row = db.execute(
                "SELECT info FROM claims WHERE scope=? AND k=?", (scope, key)
            ).fetchone()
            merged = {**(json.loads(row[0]) if row else {}), **(info or {}), "status": status}
            db.execute(
                "INSERT OR REPLACE INTO claims VALUES (?,?,?)", (scope, key, json.dumps(merged))
            )

    def release(self, scope, key):
        with self._tx() as db:
            db.execute("DELETE FROM claims WHERE scope=? AND k=?", (scope, key))

    def claims(self, scope):
        return {
            k: json.loads(v)
            for k, v in self._db().execute("SELECT k, info FROM claims WHERE scope=?", (scope,))
        }
