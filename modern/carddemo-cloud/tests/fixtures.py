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


def account(
    acct_id: int,
    bal: str = "100.50",
    limit: str = "5000.00",
    status: str = "Y",
    expiry: str = "2030-12-31",
    group: str = "TESTGRP",
    credit: str = "0",
    debit: str = "0",
) -> str:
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


ACCOUNTS = [
    account(1, "100.50"),
    account(2, "0"),
    account(3, "-5.25"),
    account(4, "9999999.99"),
    account(5, "12.34"),
]
XREFS = [
    xref("4000000000000001", 1, 1),
    xref("4000000000000002", 2, 2),
    xref("4000000000000003", 3, 3),
    xref("4000000000000004", 4, 4),
    xref("4000000000000005", 5, 5),
    xref("4000000000000055", 5, 5),
]


def customer(cust_id: int) -> str:
    from decimal import Decimal

    from carddemo.copybooks import CUSTOMER

    r = CUSTOMER.wrap()
    r["CUST-ID"] = Decimal(cust_id)
    r["CUST-FIRST-NAME"] = f"TEST-FIRST{cust_id}"
    r["CUST-MIDDLE-NAME"] = "TEST-M"
    r["CUST-LAST-NAME"] = f"TEST-LAST{cust_id}"
    r["CUST-ADDR-LINE-1"] = f"{cust_id} TEST STREET"
    r["CUST-ADDR-LINE-2"] = "SUITE 0"
    r["CUST-ADDR-LINE-3"] = "TESTVILLE"
    r["CUST-ADDR-STATE-CD"] = "ZZ"
    r["CUST-ADDR-COUNTRY-CD"] = "USA"
    r["CUST-ADDR-ZIP"] = "00000"
    r["CUST-PHONE-NUM-1"] = "(000)555-0100"
    r["CUST-PHONE-NUM-2"] = "(000)555-0199"
    r["CUST-SSN"] = Decimal(900000000 + cust_id)
    r["CUST-GOVT-ISSUED-ID"] = f"TEST-ID-{cust_id}"
    r["CUST-DOB-YYYY-MM-DD"] = "1980-01-01"
    r["CUST-EFT-ACCOUNT-ID"] = "0000000000"
    r["CUST-PRI-CARD-HOLDER-IND"] = "Y"
    r["CUST-FICO-CREDIT-SCORE"] = Decimal(700 + cust_id)
    return r.raw


# account 3 has no customer record; account 6 has a cross-reference but no account record
CUSTOMERS = [customer(i) for i in (1, 2, 4, 5, 6)]
XREFS = sorted(XREFS + [xref("4000000000000006", 6, 6)])


def bank(n_trans: int = 12) -> dict[str, list[str]]:
    return {
        "ACCTDAT": ACCOUNTS,
        "CCXREF": XREFS,
        "CXACAIX": XREFS,
        "CUSTDAT": CUSTOMERS,
        "TRANSACT": [tran(i) for i in range(1, n_trans + 1)],
    }


def card(num: str, acct: int, status: str = "Y", cvv: int = 123) -> str:
    from decimal import Decimal

    from carddemo.copybooks import CARD

    r = CARD.wrap()
    r["CARD-NUM"] = num
    r["CARD-ACCT-ID"] = Decimal(acct)
    r["CARD-CVV-CD"] = Decimal(cvv)
    r["CARD-EMBOSSED-NAME"] = f"TEST CARDHOLDER {acct}"
    r["CARD-EXPIRAION-DATE"] = "2030-12-31"
    r["CARD-ACTIVE-STATUS"] = status
    return r.raw


def cards(n: int) -> list[str]:
    return [card(f"40000000{i:08d}", i % 5 + 1, "Y" if i % 3 else "N") for i in range(1, n + 1)]
