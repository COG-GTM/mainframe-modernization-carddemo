# Synthetic data: no PHI
"""Exactly-once, atomic accumulation and shadow mode for the batch port (no COBOL needed)."""

from __future__ import annotations

import threading
import time
from decimal import Decimal

import pytest
from test_parity_batch import (
    C1,
    NOW,
    PARM,
    POST_ACCOUNTS,
    POST_XREFS,
    daily,
    intcalc_files,
    modern_dump,
    modern_store,
)

from carddemo import batch
from carddemo.store import Collation, MemoryStore, OverlayStore, SqliteStore
from carddemo.store.base import add_deltas


def store_of(kind: str, tmp_path, files):
    mem = modern_store(files)
    if kind == "memory":
        return mem
    store = SqliteStore(str(tmp_path / "carddemo.db"), Collation.ASCII)
    for coll in ("accounts", "card_xref", "tran_cat_balances", "disclosure_groups"):
        for key, doc in mem.scan(coll):
            store.insert(coll, key, doc)
    return store


def balance(store, acct: int = 1) -> Decimal:
    return Decimal(store.get("accounts", f"{acct:011d}")["acct_curr_bal"])


POST_FILES = {"CCXREF": POST_XREFS, "ACCTDAT": POST_ACCOUNTS}


@pytest.mark.parametrize("kind", ["memory", "sqlite"])
def test_posttran_replay_and_reorder_apply_once(kind, tmp_path):
    store = store_of(kind, tmp_path, POST_FILES)
    tx = [daily(i, C1, "10.00") for i in range(1, 6)]
    first = batch.PostTran(store, NOW).run(tx[:3])  # the batch stops part way
    assert balance(store) == Decimal("130.50") and not first.duplicates
    second = batch.PostTran(store, NOW).run(list(reversed(tx)))  # restart, redelivered, reordered
    assert sorted(second.duplicates) == [f"{i:016d}" for i in (1, 2, 3)]
    assert balance(store) == Decimal("150.50")
    assert len(modern_dump(store, "TRANSACT")) == 5
    assert {c["status"] for c in store.claims("POSTTRAN").values()} == {"applied"}


def test_failure_after_a_write_keeps_the_claim_as_partial():
    store = modern_store(POST_FILES)
    store.insert("transactions", f"{1:016d}", {"tran_id": f"{1:016d}"})  # TRAN-ID collision
    res = batch.PostTran(store, NOW).run([daily(1, C1, "10.00")])
    assert res.abended and res.sysout[-3] == "ERROR WRITING TO TRANSACTION FILE"
    assert res.partial == [f"{1:016d}"]
    assert store.claims("POSTTRAN")[f"{1:016d}"]["status"] == "partial"
    assert balance(store) == Decimal("110.50")  # the landed write is reported, not retried
    again = batch.PostTran(store, NOW).run([daily(1, C1, "10.00")])
    assert again.duplicates == [f"{1:016d}"] and balance(store) == Decimal("110.50")


def test_failure_before_any_write_releases_the_claim(monkeypatch):
    store = modern_store(POST_FILES)

    def broken(*args, **kwargs):
        raise ConnectionError("store unavailable")

    monkeypatch.setattr(store, "increment", broken)
    with pytest.raises(ConnectionError):
        batch.PostTran(store, NOW).run([daily(1, C1, "10.00")])
    assert store.claims("POSTTRAN") == {}
    monkeypatch.undo()
    assert batch.PostTran(store, NOW).run([daily(1, C1, "10.00")]).duplicates == []
    assert balance(store) == Decimal("110.50")


def naive_increment(self, coll, key, deltas, create=None, sets=None, digits=None):
    """Read-modify-write outside the store's lock: what a service-side accumulation does."""
    current = self.get(coll, key) or create
    time.sleep(0.002)
    updated = add_deltas(current, deltas, sets, digits)
    self.replace(coll, key, updated) if self.get(coll, key) else self.insert(coll, key, updated)
    return updated


def post_concurrently(store, workers: int = 8, each: int = 5) -> None:
    def worker(w: int) -> None:
        tx = [daily(w * 100 + i, C1, "1.00") for i in range(each)]
        batch.PostTran(store, NOW).run(tx)

    threads = [threading.Thread(target=worker, args=(w,)) for w in range(1, workers + 1)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()


@pytest.mark.parametrize("kind", ["memory", "sqlite"])
def test_concurrent_postings_do_not_lose_money(kind, tmp_path):
    store = store_of(kind, tmp_path, POST_FILES)
    post_concurrently(store)
    assert balance(store) == Decimal("140.50")
    tcat = store.get("tran_cat_balances", "00000000001010001")
    assert Decimal(tcat["tran_cat_bal"]) == Decimal("40.00")


def test_concurrency_test_fails_without_atomic_increment(monkeypatch):
    """Revert the store's atomic increment: the same concurrent run loses updates."""
    store = modern_store(POST_FILES)
    monkeypatch.setattr(MemoryStore, "increment", naive_increment)
    post_concurrently(store)
    assert balance(store) < Decimal("140.50")


def test_intcalc_rerun_for_the_same_date_charges_interest_once():
    store = modern_store(intcalc_files("mixed"))
    first = batch.IntCalc(store, NOW).run(PARM)
    before = modern_dump(store, "ACCTDAT")
    second = batch.IntCalc(store, NOW).run(PARM)
    assert len(second.duplicates) == 4 and second.transactions == []
    assert modern_dump(store, "ACCTDAT") == before
    assert len(modern_dump(store, "TRANSACT")) == len(first.transactions)
    assert first.partial == [f"{PARM}:00000000005"]  # D-BAT-05: last account never updated


def test_shadow_run_leaves_live_documents_untouched():
    live = modern_store(POST_FILES)
    before = {c: list(live.scan(c)) for c in ("accounts", "transactions", "tran_cat_balances")}
    shadow = OverlayStore(live)
    res = batch.PostTran(shadow, NOW).run([daily(1, C1, "10.00")])
    assert res.rc == 0 and balance(shadow) == Decimal("110.50")
    assert {c: list(live.scan(c)) for c in before} == before
    assert live.claims("POSTTRAN") == {}


def test_intcalc_abend_on_the_next_account_keeps_the_previous_posting_applied():
    store = modern_store(intcalc_files("mixed"))
    accts = sorted({k[:11] for k in store.keys("tran_cat_balances")})
    store.delete("accounts", accts[1])
    res = batch.IntCalc(store, NOW).run(PARM)
    assert res.abended and res.partial == []
    assert store.claims(batch.IntCalc.SCOPE)[f"{PARM}:{accts[0]}"]["status"] == "applied"
