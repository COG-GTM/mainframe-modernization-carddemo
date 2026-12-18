# Synthetic data: no PHI
"""POSTTRAN (CBTRN02C) and INTCALC (CBACT04C): the compiled COBOL against carddemo.batch.

Both sides start from identical files; every output file, every master file and the
SYSOUT lines are diffed record by record and field by field.
"""

from __future__ import annotations

import copy
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

import pytest
from fixtures import ACCOUNTS, XREFS, account, tran, xref

from carddemo import batch
from carddemo.cobol import Layout
from carddemo.copybooks import ACCOUNT, DALYTRAN, DISCGRP, TCATBAL, TRAN, datasets
from carddemo.store import Collation, MemoryStore

NOW = datetime(2024, 3, 15, 10, 11, 12)
CURRENT_DATE = "2024/03/15 10:11:12.00"
PARM = "2022071800"
REJECT_LEN = 430
LAYOUTS = {"ACCTDAT": ACCOUNT, "TCATBALF": TCATBAL, "TRANSACT": TRAN, "REJECTS": DALYTRAN}


def daily(i: int, card: str, amount: str, type_cd="01", cat=1, ts="2024-03-01") -> str:
    r = DALYTRAN.wrap(tran(i, "1", card))
    r["DALYTRAN-AMT"] = Decimal(amount)
    r["DALYTRAN-TYPE-CD"] = type_cd
    r["DALYTRAN-CAT-CD"] = Decimal(cat)
    r["DALYTRAN-ORIG-TS"] = f"{ts} 09:00:00.000000"
    return r.raw


def tcat(acct: int, type_cd: str, cat: int, bal: str, filler: str = " ") -> str:
    r = TCATBAL.wrap()
    r["TRANCAT-ACCT-ID"] = Decimal(acct)
    r["TRANCAT-TYPE-CD"] = type_cd
    r["TRANCAT-CD"] = Decimal(cat)
    r["TRAN-CAT-BAL"] = Decimal(bal)
    return r.raw[:28] + filler * 22


def disc(group: str, type_cd: str, cat: int, rate: str) -> str:
    r = DISCGRP.wrap()
    r["DIS-ACCT-GROUP-ID"] = group
    r["DIS-TRAN-TYPE-CD"] = type_cd
    r["DIS-TRAN-CAT-CD"] = Decimal(cat)
    r["DIS-INT-RATE"] = Decimal(rate)
    return r.raw


def modern_store(files: dict[str, list[str]]) -> MemoryStore:
    store = MemoryStore(Collation.ASCII)
    ds = datasets()
    for dd, records in files.items():
        d = ds[dd]
        for raw in records:
            key = raw[d.key_off : d.key_off + d.key_len]
            store.insert(d.collection, key, d.to_doc(d.layout.wrap(raw)))
    return store


def modern_dump(store: MemoryStore, dd: str) -> list[str]:
    d = datasets()[dd]
    return [d.from_doc(doc) for _, doc in store.scan(d.collection)]


def diff(cobol: dict, modern: dict) -> list[str]:
    """Field-by-field differences between two batch outcomes (empty means parity)."""
    out = []
    for name in sorted(set(cobol) | set(modern)):
        a, b = cobol.get(name), modern.get(name)
        if a == b:
            continue
        layout: Layout | None = LAYOUTS.get(name)
        if not isinstance(a, list) or not isinstance(b, list) or layout is None:
            out.append(f"{name}: cobol={a!r} modern={b!r}")
            continue
        if len(a) != len(b):
            out.append(f"{name}: {len(a)} records in COBOL, {len(b)} in modern")
        for i, (ra, rb) in enumerate(zip(a, b, strict=False)):
            fa, fb = layout.wrap(ra[: layout.length]), layout.wrap(rb[: layout.length])
            before = len(out)
            for field in layout.items:
                if fa[field] != fb[field]:
                    out.append(f"{name}[{i}].{field}: cobol={fa[field]!r} modern={fb[field]!r}")
            if len(out) == before and fa.raw != fb.raw:
                out.append(f"{name}[{i}] FILLER bytes: cobol={fa.raw!r} modern={fb.raw!r}")
            if ra[layout.length :] != rb[layout.length :]:
                out.append(
                    f"{name}[{i}] trailer: {ra[layout.length :]!r} != {rb[layout.length :]!r}"
                )
    return out


def cobol_sysout(run) -> list[str]:
    return [line for line in run.lines if not line.startswith("CEE3ABD")]


def run_posttran(cobol, tmp_path, files):
    from harness import records as R

    xref_layout = copy.copy(R.XREF)  # CBTRN02C declares no ALTERNATE RECORD KEY
    xref_layout.alt_key = None
    dds = {
        "DALYTRAN": cobol.write_sequential(tmp_path / "daly.dat", files["DALYTRAN"], 350),
        "TRANFILE": cobol.load_indexed(tmp_path / "tran.idx", R.TRAN, []),
        "XREFFILE": cobol.load_indexed(tmp_path / "xref.idx", xref_layout, files["CCXREF"]),
        "DALYREJS": tmp_path / "rejs.dat",
        "ACCTFILE": cobol.load_indexed(tmp_path / "acct.idx", R.ACCOUNT, files["ACCTDAT"]),
        "TCATBALF": cobol.load_indexed(tmp_path / "tcat.idx", R.TCATBAL, files["TCATBALF"]),
    }
    run = cobol.run("CBTRN02C", dds, current_date=CURRENT_DATE)
    rejs = tmp_path / "rejs.dat"
    expected = {
        "rc": "ABEND" if run.abended else run.returncode,
        "sysout": cobol_sysout(run),
        "REJECTS": cobol.read_sequential(rejs, REJECT_LEN) if rejs.exists() else [],
        "TRANSACT": cobol.dump_indexed(dds["TRANFILE"], R.TRAN),
        "ACCTDAT": cobol.dump_indexed(dds["ACCTFILE"], R.ACCOUNT),
        "TCATBALF": cobol.dump_indexed(dds["TCATBALF"], R.TCATBAL),
    }
    store = modern_store({k: v for k, v in files.items() if k != "DALYTRAN"})
    res = batch.PostTran(store, NOW).run(files["DALYTRAN"])
    actual = {
        "rc": "ABEND" if res.abended else res.rc,
        "sysout": [line.rstrip() for line in res.sysout],  # RunResult.lines are rstripped
        "REJECTS": res.rejects,
        "TRANSACT": modern_dump(store, "TRANSACT"),
        "ACCTDAT": modern_dump(store, "ACCTDAT"),
        "TCATBALF": modern_dump(store, "TCATBALF"),
    }
    return expected, actual, res


def run_intcalc(cobol, tmp_path, files):
    from harness import records as R

    dds = {
        "TCATBALF": cobol.load_indexed(tmp_path / "tcat.idx", R.TCATBAL, files["TCATBALF"]),
        "XREFFILE": cobol.load_indexed(tmp_path / "xref.idx", R.XREF, files["CCXREF"]),
        "ACCTFILE": cobol.load_indexed(tmp_path / "acct.idx", R.ACCOUNT, files["ACCTDAT"]),
        "DISCGRP": cobol.load_indexed(tmp_path / "disc.idx", R.DISCGRP, files["DISCGRP"]),
        "TRANSACT": tmp_path / "systran.dat",
    }
    run = cobol.run("CBACT04C", dds, parm=PARM, current_date=CURRENT_DATE)
    out = tmp_path / "systran.dat"
    expected = {
        "rc": "ABEND" if run.abended else run.returncode,
        "sysout": cobol_sysout(run),
        "TRANSACT": cobol.read_sequential(out, TRAN.length) if out.exists() else [],
        "ACCTDAT": cobol.dump_indexed(dds["ACCTFILE"], R.ACCOUNT),
        "TCATBALF": cobol.dump_indexed(dds["TCATBALF"], R.TCATBAL),
    }
    store = modern_store(files)
    res = batch.IntCalc(store, NOW).run(PARM)
    actual = {
        "rc": "ABEND" if res.abended else res.rc,
        "sysout": [line.rstrip() for line in res.sysout],  # RunResult.lines are rstripped
        "TRANSACT": [  # as stored, in write order: what transaction inquiries read
            datasets()["TRANSACT"].from_doc(store.get("transactions", t[:16]))
            for t in res.transactions
        ],
        "ACCTDAT": modern_dump(store, "ACCTDAT"),
        "TCATBALF": modern_dump(store, "TCATBALF"),
    }
    return expected, actual, res


C1, C2, C3, C5, C55, C6, C7 = (f"40000000000000{n:02d}" for n in (1, 2, 3, 5, 55, 6, 7))
POST_ACCOUNTS = ACCOUNTS + [account(7, "0", "9999999999.99", credit="9999999999.00")]
POST_XREFS = sorted(XREFS + [xref(C7, 7, 7)])

POSTTRAN_CASES = {
    "mixed": [
        daily(1, C1, "50.00"),  # TRAN-CAT-BAL overflows S9(9)V99
        daily(2, C1, "25.00", cat=2),  # created: FILLER left by the previous READ INTO
        daily(3, C1, "-30.00", type_cd="02"),  # payment: cycle debit
        daily(4, "4000000000000099", "1.00"),  # 100
        daily(5, C6, "1.00"),  # 101: xref but no account
        daily(6, C2, "6000.00"),  # 102
        daily(7, C3, "10.00", ts="2031-01-02"),  # 103
        daily(8, C2, "6000.00", ts="2031-01-02"),  # 102 then 103: 103 wins
        daily(9, C7, "5.00"),  # WS-TEMP-BAL overflow keeps it under the limit
        daily(10, C5, "1.00"),
        daily(11, C55, "2.00"),  # second card, same account and category
        daily(12, C4 := "4000000000000004", "-0.01", type_cd="03", cat=9999),
        daily(13, C2, "5000.00", ts="2030-12-31"),  # limit and expiry boundaries: accepted
        daily(14, C2, "0.01"),  # now over the limit by one cent
    ],
    "empty": [],
    "all-accepted": [daily(i, C1, f"{i}.11") for i in range(1, 6)],
    "all-rejected": [daily(i, "4000000000000099", "1.00") for i in range(1, 4)],
}


@pytest.mark.parametrize("case", POSTTRAN_CASES)
def test_posttran_parity(cobol, tmp_path, case):
    files = {
        "DALYTRAN": POSTTRAN_CASES[case],
        "CCXREF": POST_XREFS,
        "ACCTDAT": POST_ACCOUNTS,
        "TCATBALF": [tcat(1, "01", 1, "999999999.99", "0"), tcat(2, "01", 1, "10.00")],
    }
    expected, actual, res = run_posttran(cobol, tmp_path, files)
    assert diff(expected, actual) == []
    assert not res.partial and not res.duplicates


INT_ACCOUNTS = [
    account(1, "100.50"),
    account(2, "0", group="NOGRP", credit="5.00", debit="7.00"),
    account(4, "9999999.99"),
    account(5, "-12.34", group="BIGGRP"),
]
INT_DISC = [
    disc("TESTGRP", "01", 1, "15.00"),
    disc("TESTGRP", "01", 2, "24.99"),
    disc("TESTGRP", "02", 1, "0"),
    disc("DEFAULT", "01", 1, "18.50"),
    disc("DEFAULT", "03", 3, "-1.25"),
    disc("BIGGRP", "01", 1, "9999.99"),
]
INT_TCATS = [
    tcat(1, "01", 1, "1000.00"),
    tcat(1, "01", 2, "-250.55"),  # negative interest truncates toward zero
    tcat(1, "02", 1, "777.77"),  # rate 0: no transaction
    tcat(2, "01", 1, "123456.78"),  # group missing: DEFAULT rate
    tcat(2, "03", 3, "0.07"),
    tcat(4, "01", 1, "33.33"),
    tcat(5, "01", 1, "999999999.99"),  # WS-MONTHLY-INT overflows; last account
]
INTCALC_CASES = {
    "mixed": (INT_TCATS, INT_ACCOUNTS),
    "single-account": (INT_TCATS[:3], INT_ACCOUNTS),
    "empty": ([], INT_ACCOUNTS),
    "account-missing": (INT_TCATS[:2] + [tcat(3, "01", 1, "1.00")], INT_ACCOUNTS),
    "xref-missing": (INT_TCATS[:2] + [tcat(8, "01", 1, "1.00")], INT_ACCOUNTS + [account(8)]),
    "default-missing": (
        INT_TCATS[:1] + [tcat(2, "04", 4, "1.00")] + INT_TCATS[5:],
        INT_ACCOUNTS,
    ),
}


def intcalc_files(case: str) -> dict[str, list[str]]:
    tcats, accounts = INTCALC_CASES[case]
    # CBACT04C's ALTERNATE RECORD KEY has no WITH DUPLICATES: one card per account
    xrefs = [x for x in XREFS if not x.startswith(C55)]
    return {"TCATBALF": tcats, "ACCTDAT": accounts, "CCXREF": xrefs, "DISCGRP": INT_DISC}


@pytest.mark.parametrize("case", INTCALC_CASES)
def test_intcalc_parity(cobol, tmp_path, case):
    expected, actual, res = run_intcalc(cobol, tmp_path, intcalc_files(case))
    assert diff(expected, actual) == []
    assert not res.duplicates


def test_seeded_rounding_regression_fails_the_gate(cobol, tmp_path, monkeypatch):
    """Swap truncation for half-up rounding in the interest calculation: the gate must see it."""
    real_fit = batch.fit

    def half_up(value, length, scale=0, signed=True):
        return real_fit(
            Decimal(value).quantize(Decimal(1).scaleb(-scale), ROUND_HALF_UP), length, scale, signed
        )

    monkeypatch.setattr(batch, "fit", half_up)
    expected, actual, _ = run_intcalc(cobol, tmp_path, intcalc_files("mixed"))
    found = diff(expected, actual)
    assert any(".TRAN-AMT:" in d for d in found), found
    assert any(".ACCT-CURR-BAL:" in d for d in found), found


def test_duplicate_daily_id_deviation(cobol, tmp_path):
    """D-BAT-01. COBOL posts the duplicate's balances, then abends on the TRANSACT write
    (a partial nobody is told about); the port refuses the duplicate before any write."""
    files = {
        "DALYTRAN": [daily(1, C1, "10.00"), daily(1, C1, "10.00"), daily(2, C2, "1.00")],
        "CCXREF": POST_XREFS,
        "ACCTDAT": POST_ACCOUNTS,
        "TCATBALF": [],
    }
    expected, actual, res = run_posttran(cobol, tmp_path, files)
    assert expected["rc"] == "ABEND"
    assert expected["sysout"][-3:] == [
        "ERROR WRITING TO TRANSACTION FILE",
        "FILE STATUS IS: NNNN0022",
        "ABENDING PROGRAM",
    ]
    assert ACCOUNT.wrap(expected["ACCTDAT"][0]).num("ACCT-CURR-BAL") == Decimal("120.50")
    assert res.duplicates == [f"{1:016d}"] and actual["rc"] == 0
    assert ACCOUNT.wrap(actual["ACCTDAT"][0]).num("ACCT-CURR-BAL") == Decimal("110.50")
    assert len(actual["TRANSACT"]) == 2
