# Synthetic data: no PHI
"""Synthetic fixed-width records built from the copybook layouts. All names are obviously
fake; user IDs use the TEST- prefix. Numeric keys (transaction IDs, account and card
numbers) cannot carry a prefix because the copybooks define them as digits."""
from __future__ import annotations

from carddemo.copybooks import TRAN, USRSEC


def user(uid: str, utype: str = "U", fname: str | None = None, pwd: str = "TESTPASS") -> str:
    r = USRSEC.wrap()
    r["SEC-USR-ID"] = uid
    r["SEC-USR-FNAME"] = fname or f"TESTFIRST{uid[-3:]}"
    r["SEC-USR-LNAME"] = f"TESTLAST{uid[-3:]}"
    r["SEC-USR-PWD"] = pwd
    r["SEC-USR-TYPE"] = utype
    return r.raw


def users(n: int) -> list[str]:
    """``n`` regular users plus the TEST-ADM administrator."""
    return [user("TEST-ADM", "A")] + [user(f"TEST-{i:03d}") for i in range(1, n + 1)]


def tran(i: int, amount: str = "12.34", card: str = "4000000000000001") -> str:
    from decimal import Decimal
    r = TRAN.wrap()
    r["TRAN-ID"] = f"{i:016d}"
    r["TRAN-TYPE-CD"] = "01"
    r["TRAN-CAT-CD"] = Decimal(1)
    r["TRAN-SOURCE"] = "POS TERM"
    r["TRAN-DESC"] = f"TEST PURCHASE {i}"
    r["TRAN-AMT"] = Decimal(amount) * (-1 if i % 7 == 0 else 1)
    r["TRAN-MERCHANT-ID"] = Decimal(100000000 + i)
    r["TRAN-MERCHANT-NAME"] = f"TEST MERCHANT {i}"
    r["TRAN-MERCHANT-CITY"] = "TESTVILLE"
    r["TRAN-MERCHANT-ZIP"] = "00000"
    r["TRAN-CARD-NUM"] = card
    r["TRAN-ORIG-TS"] = f"2024-0{1 + i % 9}-{10 + i % 18:02d} 10:00:00.000000"
    r["TRAN-PROC-TS"] = f"2024-0{1 + i % 9}-{10 + i % 18:02d} 11:00:00.000000"
    return r.raw


def account(acct_id: int, bal: str = "100.50", limit: str = "5000.00", status: str = "Y",
            expiry: str = "2030-12-31", group: str = "TESTGRP", credit: str = "0",
            debit: str = "0") -> str:
    from decimal import Decimal

    from carddemo.copybooks import ACCOUNT
    r = ACCOUNT.wrap()
    r["ACCT-ID"] = Decimal(acct_id)
    r["ACCT-ACTIVE-STATUS"] = status
    r["ACCT-CURR-BAL"] = Decimal(bal)
    r["ACCT-CREDIT-LIMIT"] = Decimal(limit)
    r["ACCT-CASH-CREDIT-LIMIT"] = Decimal(limit) / 2
    r["ACCT-OPEN-DATE"] = "2020-01-15"
    r["ACCT-EXPIRAION-DATE"] = expiry
    r["ACCT-REISSUE-DATE"] = "2025-01-15"
    r["ACCT-CURR-CYC-CREDIT"] = Decimal(credit)
    r["ACCT-CURR-CYC-DEBIT"] = Decimal(debit)
    r["ACCT-ADDR-ZIP"] = "00000"
    r["ACCT-GROUP-ID"] = group
    return r.raw


def xref(card: str, cust: int, acct: int) -> str:
    from decimal import Decimal

    from carddemo.copybooks import XREF
    r = XREF.wrap()
    r["XREF-CARD-NUM"] = card
    r["XREF-CUST-ID"] = Decimal(cust)
    r["XREF-ACCT-ID"] = Decimal(acct)
    return r.raw


ACCOUNTS = [account(1, "100.50"), account(2, "0"), account(3, "-5.25"),
            account(4, "9999999.99"), account(5, "12.34")]
XREFS = [xref("4000000000000001", 1, 1), xref("4000000000000002", 2, 2),
         xref("4000000000000003", 3, 3), xref("4000000000000004", 4, 4),
         xref("4000000000000005", 5, 5), xref("4000000000000055", 5, 5)]


def bank(n_trans: int = 12) -> dict[str, list[str]]:
    return {"ACCTDAT": ACCOUNTS, "CCXREF": XREFS, "CXACAIX": XREFS,
            "TRANSACT": [tran(i) for i in range(1, n_trans + 1)]}
