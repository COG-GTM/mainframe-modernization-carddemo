from __future__ import annotations

import abc
import contextlib
from collections.abc import Iterator
from decimal import Decimal
from enum import StrEnum


class DuplicateKey(Exception):
    pass


class NotFound(Exception):
    pass


class Collation(StrEnum):
    """Byte order used for key comparison and browse ordering."""

    EBCDIC = "ebcdic"
    ASCII = "ascii"

    def sort_key(self, key: str) -> bytes:
        if self is Collation.EBCDIC:  # HIGH-VALUES is X'FF', which is U+009F in cp037
            return key.replace("\xff", "\x9f").encode("cp037")
        return key.encode("latin-1")


class DocumentStore(abc.ABC):
    """Keyed documents per collection with ordered browse and atomic updates."""

    collation: Collation

    @abc.abstractmethod
    def get(self, coll: str, key: str) -> dict | None: ...

    @abc.abstractmethod
    def insert(self, coll: str, key: str, doc: dict) -> None:
        """Raise DuplicateKey if the key exists."""

    @abc.abstractmethod
    def replace(self, coll: str, key: str, doc: dict) -> None:
        """Raise NotFound if the key is absent."""

    @abc.abstractmethod
    def delete(self, coll: str, key: str) -> None:
        """Raise NotFound if the key is absent."""

    @abc.abstractmethod
    def keys(self, coll: str) -> list[str]:
        """All keys in collation order."""

    @abc.abstractmethod
    def lock(self, coll: str, key: str) -> contextlib.AbstractContextManager:
        """Exclusive lock spanning a read-modify-write of one document."""

    @abc.abstractmethod
    def increment(
        self,
        coll: str,
        key: str,
        deltas: dict[str, Decimal],
        create: dict | None = None,
        sets: dict[str, Decimal] | None = None,
        digits: dict[str, tuple[int, int]] | None = None,
    ) -> dict:
        """Atomically add ``deltas`` to decimal fields (stored as strings), then store ``sets``.

        ``digits`` gives a field's PIC S9(n)V9(s) as (n, s): the sum is stored the way COBOL
        ADD does without ON SIZE ERROR (excess decimals and high-order digits dropped).
        When the document is absent it is created from ``create`` (with the deltas
        applied) or NotFound is raised. Returns the stored document.
        """

    @abc.abstractmethod
    def claim(self, scope: str, key: str, info: dict) -> bool:
        """Durably record an idempotency key; False if it was already recorded."""

    @abc.abstractmethod
    def settle(self, scope: str, key: str, status: str, info: dict | None = None) -> None: ...

    @abc.abstractmethod
    def release(self, scope: str, key: str) -> None: ...

    @abc.abstractmethod
    def claims(self, scope: str) -> dict[str, dict]: ...

    def scan(self, coll: str) -> Iterator[tuple[str, dict]]:
        for k in self.keys(coll):
            doc = self.get(coll, k)
            if doc is not None:
                yield k, doc


def add_deltas(
    doc: dict,
    deltas: dict[str, Decimal],
    sets: dict[str, Decimal] | None = None,
    digits: dict[str, tuple[int, int]] | None = None,
) -> dict:
    from ..cobol import fit

    out = dict(doc)
    if "_raw" in out:  # raw bytes kept for a field would hide its new value
        changed = set(deltas) | set(sets or {})
        out["_raw"] = {
            k: v for k, v in out["_raw"].items() if k.lower().replace("-", "_") not in changed
        }
    for field, delta in deltas.items():
        value = Decimal(out.get(field) or "0") + delta
        if digits and field in digits:
            value = fit(value, *digits[field])
        out[field] = str(value)
    for field, value in (sets or {}).items():
        out[field] = str(value)
    return out
