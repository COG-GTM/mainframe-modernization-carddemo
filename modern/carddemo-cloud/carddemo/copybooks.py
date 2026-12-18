"""Record layouts transcribed from app/cpy (field names, order and PICTUREs are the
copybook's; tests/test_contracts.py re-parses the copybooks to catch drift) and the
CICS datasets from app/csd/CARDDEMO.CSD mapped onto document-store collections."""

from __future__ import annotations

import re
from decimal import Decimal

from .cics import Dataset
from .cobol import G, Layout, N, Rec, S, X, encode_zoned

COMMAREA_FIELDS = (
    G(
        "CDEMO-GENERAL-INFO",
        X("CDEMO-FROM-TRANID", 4),
        X("CDEMO-FROM-PROGRAM", 8),
        X("CDEMO-TO-TRANID", 4),
        X("CDEMO-TO-PROGRAM", 8),
        X("CDEMO-USER-ID", 8),
        X("CDEMO-USER-TYPE", 1),
        N("CDEMO-PGM-CONTEXT", 1),
    ),
    G(
        "CDEMO-CUSTOMER-INFO",
        N("CDEMO-CUST-ID", 9),
        X("CDEMO-CUST-FNAME", 25),
        X("CDEMO-CUST-MNAME", 25),
        X("CDEMO-CUST-LNAME", 25),
    ),
    G("CDEMO-ACCOUNT-INFO", N("CDEMO-ACCT-ID", 11), X("CDEMO-ACCT-STATUS", 1)),
    G("CDEMO-CARD-INFO", N("CDEMO-CARD-NUM", 16)),
    G("CDEMO-MORE-INFO", X("CDEMO-LAST-MAP", 7), X("CDEMO-LAST-MAPSET", 7)),
)
COMMAREA = Layout("CARDDEMO-COMMAREA (COCOM01Y)", *COMMAREA_FIELDS)


def commarea_with(name: str, *ext) -> Layout:
    """CARDDEMO-COMMAREA followed by a program's own 05-level extension."""
    return Layout(name, *COMMAREA_FIELDS, *ext)


ACCOUNT = Layout(
    "ACCOUNT-RECORD (CVACT01Y)",
    N("ACCT-ID", 11),
    X("ACCT-ACTIVE-STATUS", 1),
    S("ACCT-CURR-BAL", 12, 2),
    S("ACCT-CREDIT-LIMIT", 12, 2),
    S("ACCT-CASH-CREDIT-LIMIT", 12, 2),
    X("ACCT-OPEN-DATE", 10),
    X("ACCT-EXPIRAION-DATE", 10),
    X("ACCT-REISSUE-DATE", 10),
    S("ACCT-CURR-CYC-CREDIT", 12, 2),
    S("ACCT-CURR-CYC-DEBIT", 12, 2),
    X("ACCT-ADDR-ZIP", 10),
    X("ACCT-GROUP-ID", 10),
    X("FILLER", 178),
)

CARD = Layout(
    "CARD-RECORD (CVACT02Y)",
    X("CARD-NUM", 16),
    N("CARD-ACCT-ID", 11),
    N("CARD-CVV-CD", 3),
    X("CARD-EMBOSSED-NAME", 50),
    X("CARD-EXPIRAION-DATE", 10),
    X("CARD-ACTIVE-STATUS", 1),
    X("FILLER", 59),
)

XREF = Layout(
    "CARD-XREF-RECORD (CVACT03Y)",
    X("XREF-CARD-NUM", 16),
    N("XREF-CUST-ID", 9),
    N("XREF-ACCT-ID", 11),
    X("FILLER", 14),
)

CUSTOMER = Layout(
    "CUSTOMER-RECORD (CVCUS01Y)",
    N("CUST-ID", 9),
    X("CUST-FIRST-NAME", 25),
    X("CUST-MIDDLE-NAME", 25),
    X("CUST-LAST-NAME", 25),
    X("CUST-ADDR-LINE-1", 50),
    X("CUST-ADDR-LINE-2", 50),
    X("CUST-ADDR-LINE-3", 50),
    X("CUST-ADDR-STATE-CD", 2),
    X("CUST-ADDR-COUNTRY-CD", 3),
    X("CUST-ADDR-ZIP", 10),
    X("CUST-PHONE-NUM-1", 15),
    X("CUST-PHONE-NUM-2", 15),
    N("CUST-SSN", 9),
    X("CUST-GOVT-ISSUED-ID", 20),
    X("CUST-DOB-YYYY-MM-DD", 10),
    X("CUST-EFT-ACCOUNT-ID", 10),
    X("CUST-PRI-CARD-HOLDER-IND", 1),
    N("CUST-FICO-CREDIT-SCORE", 3),
    X("FILLER", 168),
)

TCATBAL = Layout(
    "TRAN-CAT-BAL-RECORD (CVTRA01Y)",
    G("TRAN-CAT-KEY", N("TRANCAT-ACCT-ID", 11), X("TRANCAT-TYPE-CD", 2), N("TRANCAT-CD", 4)),
    S("TRAN-CAT-BAL", 11, 2),
    X("FILLER", 22),
)

DISCGRP = Layout(
    "DIS-GROUP-RECORD (CVTRA02Y)",
    G(
        "DIS-GROUP-KEY",
        X("DIS-ACCT-GROUP-ID", 10),
        X("DIS-TRAN-TYPE-CD", 2),
        N("DIS-TRAN-CAT-CD", 4),
    ),
    S("DIS-INT-RATE", 6, 2),
    X("FILLER", 28),
)

TRANTYPE = Layout(
    "TRAN-TYPE-RECORD (CVTRA03Y)", X("TRAN-TYPE", 2), X("TRAN-TYPE-DESC", 50), X("FILLER", 8)
)

TRANCATG = Layout(
    "TRAN-CAT-RECORD (CVTRA04Y)",
    G("TRAN-CAT-KEY", X("TRAN-TYPE-CD", 2), N("TRAN-CAT-CD", 4)),
    X("TRAN-CAT-TYPE-DESC", 50),
    X("FILLER", 4),
)

TRAN_FIELDS = (
    X("TRAN-ID", 16),
    X("TRAN-TYPE-CD", 2),
    N("TRAN-CAT-CD", 4),
    X("TRAN-SOURCE", 10),
    X("TRAN-DESC", 100),
    S("TRAN-AMT", 11, 2),
    N("TRAN-MERCHANT-ID", 9),
    X("TRAN-MERCHANT-NAME", 50),
    X("TRAN-MERCHANT-CITY", 50),
    X("TRAN-MERCHANT-ZIP", 10),
    X("TRAN-CARD-NUM", 16),
    X("TRAN-ORIG-TS", 26),
    X("TRAN-PROC-TS", 26),
)
TRAN = Layout("TRAN-RECORD (CVTRA05Y)", *TRAN_FIELDS, X("FILLER", 20))

DALYTRAN = Layout(
    "DALYTRAN-RECORD (CVTRA06Y)",
    *(
        X("DALYTRAN" + f.name[4:], f.length)
        if f.kind == "X"
        else (S if f.kind == "S9" else N)("DALYTRAN" + f.name[4:], f.length, f.scale)
        for f in TRAN_FIELDS
    ),
    X("FILLER", 20),
)

USRSEC = Layout(
    "SEC-USER-DATA (CSUSR01Y)",
    X("SEC-USR-ID", 8),
    X("SEC-USR-FNAME", 20),
    X("SEC-USR-LNAME", 20),
    X("SEC-USR-PWD", 8),
    X("SEC-USR-TYPE", 1),
    X("SEC-USR-FILLER", 23),
)


def _doc_name(cobol_name: str) -> str:
    return cobol_name.lower().replace("-", "_")


def to_doc(layout: Layout):
    """Canonical document: X(n) trimmed, numerics as Decimal strings (never floats).

    Bytes the canonical form cannot carry (non-numeric content in a PIC 9 field, a FILLER that
    is not spaces) go verbatim under ``_raw`` so a document round-trips to the exact record
    (ruling D-STO-01). Clean data never produces a ``_raw`` entry.
    """
    leaves = [(n, f) for n, (_, f) in layout.items.items() if not f.children and not f.redefines]
    named = {i for off, f in layout.items.values() for i in range(off, off + f.length)}
    fillers = [
        (m.start(), m.end())
        for m in re.finditer(
            "1+", "".join("0" if i in named else "1" for i in range(layout.length))
        )
    ]

    def convert(rec: Rec) -> dict:
        doc: dict = {}
        raw: dict[str, str] = {}
        for start, end in fillers:
            if rec.raw[start:end].strip(" "):
                raw[f"FILLER@{start}"] = rec.raw[start:end]
        for name, f in leaves:
            text = rec[name]
            if name.endswith("FILLER"):
                if text.strip(" "):
                    raw[name] = text
            elif f.kind == "X":
                doc[_doc_name(name)] = text.rstrip(" ")
            else:
                value = rec.num(name)
                doc[_doc_name(name)] = str(value) if f.scale else int(value)
                if encode_zoned(value, f.length, f.scale, f.kind == "S9") != text:
                    raw[name] = text
        if raw:
            doc["_raw"] = raw
        return doc

    return convert


def from_doc(layout: Layout):
    leaves = [
        (n, f)
        for n, (_, f) in layout.items.items()
        if not f.children and not f.redefines and not n.endswith("FILLER")
    ]

    def convert(doc: dict) -> str:
        rec = layout.wrap()
        for name, f in leaves:
            v = doc.get(_doc_name(name))
            if v is None:
                continue
            rec[name] = Decimal(str(v)) if f.kind != "X" else v
        for name, text in doc.get("_raw", {}).items():
            if name.startswith("FILLER@"):
                start = int(name[7:])
                rec.raw = rec.raw[:start] + text + rec.raw[start + len(text) :]
            else:
                rec.put(name, text)
        return rec.raw

    return convert


def _ds(coll: str, layout: Layout, key_off: int, key_len: int, unique: bool = True) -> Dataset:
    return Dataset(coll, layout, key_off, key_len, unique, to_doc(layout), from_doc(layout))


def datasets() -> dict[str, Dataset]:
    """CICS FILE definitions (CARDDEMO.CSD) and batch DD names over the collections."""
    return {
        "ACCTDAT": _ds("accounts", ACCOUNT, 0, 11),
        "CARDDAT": _ds("cards", CARD, 0, 16),
        "CARDAIX": _ds("cards", CARD, 16, 11, unique=False),
        "CUSTDAT": _ds("customers", CUSTOMER, 0, 9),
        "CCXREF": _ds("card_xref", XREF, 0, 16),
        "CXACAIX": _ds("card_xref", XREF, 25, 11, unique=False),
        "TRANSACT": _ds("transactions", TRAN, 0, 16),
        "USRSEC": _ds("users", USRSEC, 0, 8),
        "TCATBALF": _ds("tran_cat_balances", TCATBAL, 0, 17),
        "DISCGRP": _ds("disclosure_groups", DISCGRP, 0, 16),
        "TRANTYPE": _ds("tran_types", TRANTYPE, 0, 2),
        "TRANCATG": _ds("tran_categories", TRANCATG, 0, 6),
    }
