"""Batch programs over the document store, paragraph for paragraph.

* ``PostTran`` is CBTRN02C (JCL POSTTRAN): validate the daily transactions, post the
  good ones to the category balances, the account and the transaction master, and
  write the rest to the rejects file.
* ``IntCalc`` is CBACT04C (JCL INTCALC): monthly interest per category balance from the
  disclosure group rates, written as interest transactions and added to the account.

Differences from the COBOL are deliberate and listed in docs/phase0-contracts.md: each
posting is guarded by a durable idempotency claim (D-BAT-01), balances are accumulated
atomically in the store (D-BAT-02) and a write that lands before a failure is reported
as a partial instead of being silently left behind (D-BAT-03).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, localcontext
from typing import NoReturn

from .cobol import Rec, fit
from .copybooks import ACCOUNT, DALYTRAN, DISCGRP, TCATBAL, TRAN, XREF, datasets
from .store import DocumentStore, DuplicateKey, NotFound

MONEY_12 = (12, 2)  # ACCT-CURR-BAL, ACCT-CURR-CYC-CREDIT/DEBIT: PIC S9(10)V99
MONEY_11 = (11, 2)  # TRAN-CAT-BAL, WS-TEMP-BAL, WS-MONTHLY-INT, WS-TOTAL-INT: PIC S9(09)V99


@dataclass
class BatchResult:
    rc: int = 0
    sysout: list[str] = field(default_factory=list)
    rejects: list[str] = field(default_factory=list)  # DALYREJS records
    transactions: list[str] = field(default_factory=list)  # TRAN records written this run
    abended: bool = False
    duplicates: list[str] = field(default_factory=list)  # keys already applied: skipped
    partial: list[str] = field(default_factory=list)  # keys with a write but no completion


class Abend(Exception):
    """9999-ABEND-PROGRAM (CALL 'CEE3ABD', ABCODE 999)."""


class _Batch:
    SCOPE = ""

    def __init__(self, store: DocumentStore, now: datetime):
        self.store = store
        self.ds = datasets()
        self.out = BatchResult()
        hundredths = now.microsecond // 10000
        # Z-GET-DB2-FORMAT-TIMESTAMP from FUNCTION CURRENT-DATE
        self.db2_ts = now.strftime("%Y-%m-%d-%H.%M.%S.") + f"{hundredths:02d}0000"

    def read(self, dd: str, key: str) -> Rec | None:
        ds = self.ds[dd]
        doc = self.store.get(ds.collection, key)
        return None if doc is None else ds.layout.wrap(ds.from_doc(doc))

    def abend(self, message: str, status: str) -> NoReturn:
        """DISPLAY message, 9910-DISPLAY-IO-STATUS, 9999-ABEND-PROGRAM."""
        self.out.sysout += [message, f"FILE STATUS IS: NNNN00{status}", "ABENDING PROGRAM"]
        self.out.abended = True
        self.out.rc = 999
        raise Abend

    def finish_claim(self, key: str, wrote: bool, status: str = "applied") -> None:
        """Keep the claim once anything was written; release it when nothing was."""
        if status == "applied":
            self.store.settle(self.SCOPE, key, status)
        elif wrote:
            self.store.settle(self.SCOPE, key, "partial", {"reason": status})
            self.out.partial.append(key)
        else:
            self.store.release(self.SCOPE, key)


class PostTran(_Batch):
    """CBTRN02C."""

    SCOPE = "POSTTRAN"

    def __init__(self, store: DocumentStore, now: datetime):
        super().__init__(store, now)
        self.xref = XREF.wrap()
        self.tcatbal_filler = " " * 22  # TRAN-CAT-BAL-RECORD FILLER as the last READ INTO left it

    def run(self, daily: list[str]) -> BatchResult:
        out = self.out
        out.sysout.append("START OF EXECUTION OF PROGRAM CBTRN02C")
        count = rejects = 0
        try:
            for raw in daily:  # 1000-DALYTRAN-GET-NEXT
                tran = DALYTRAN.wrap(raw)
                count += 1
                key = tran["DALYTRAN-ID"]
                if not self.store.claim(self.SCOPE, key, {"card": tran["DALYTRAN-CARD-NUM"]}):
                    out.duplicates.append(key)  # already applied: not re-validated
                    continue
                try:
                    reason, desc = self.validate_tran(tran)
                except BaseException:
                    self.store.release(self.SCOPE, key)
                    raise
                if reason == 0:
                    self.post_transaction(tran)
                else:
                    self.store.release(self.SCOPE, key)
                    rejects += 1
                    out.rejects.append(raw + f"{reason:04d}" + desc.ljust(76))  # 2500
        except Abend:
            return out
        out.sysout += [
            f"TRANSACTIONS PROCESSED :{count:09d}",
            f"TRANSACTIONS REJECTED  :{rejects:09d}",
        ]
        out.rc = 4 if rejects else 0
        out.sysout.append("END OF EXECUTION OF PROGRAM CBTRN02C")
        return out

    def validate_tran(self, tran: Rec) -> tuple[int, str]:
        """1500-VALIDATE-TRAN: 1500-A-LOOKUP-XREF then 1500-B-LOOKUP-ACCT. A later check
        overwrites an earlier one's reason, so an expired overlimit transaction is a 103."""
        xref = self.read("CCXREF", tran["DALYTRAN-CARD-NUM"])
        if xref is None:
            return 100, "INVALID CARD NUMBER FOUND"
        self.xref = xref
        acct = self.read("ACCTDAT", xref["XREF-ACCT-ID"])
        if acct is None:
            return 101, "ACCOUNT RECORD NOT FOUND"
        reason, desc = 0, ""
        temp_bal = fit(
            acct.num("ACCT-CURR-CYC-CREDIT")
            - acct.num("ACCT-CURR-CYC-DEBIT")
            + tran.num("DALYTRAN-AMT"),
            *MONEY_11,
        )
        if not acct.num("ACCT-CREDIT-LIMIT") >= temp_bal:
            reason, desc = 102, "OVERLIMIT TRANSACTION"
        if not acct["ACCT-EXPIRAION-DATE"] >= tran["DALYTRAN-ORIG-TS"][:10]:
            reason, desc = 103, "TRANSACTION RECEIVED AFTER ACCT EXPIRATION"
        return reason, desc

    def post_transaction(self, tran: Rec) -> None:
        """2000-POST-TRANSACTION; run() claimed DALYTRAN-ID before validating."""
        key = tran["DALYTRAN-ID"]
        record = tran.raw[:304] + self.db2_ts + " " * 20  # TRAN-RECORD, TRAN-PROC-TS now
        wrote = False
        try:
            self.update_tcatbal(tran)
            wrote = True
            self.update_account_rec(tran)
            self.write_transaction_file(record)
        except BaseException as exc:
            self.finish_claim(key, wrote, type(exc).__name__)
            raise
        self.finish_claim(key, wrote)

    def update_tcatbal(self, tran: Rec) -> None:
        """2700-UPDATE-TCATBAL: 2700-A-CREATE-TCATBAL-REC or 2700-B-UPDATE-TCATBAL-REC."""
        ds = self.ds["TCATBALF"]
        key = self.xref["XREF-ACCT-ID"] + tran["DALYTRAN-TYPE-CD"] + tran["DALYTRAN-CAT-CD"]
        current = self.store.get(ds.collection, key)
        if current is None:
            self.out.sysout.append(f"TCATBAL record not found for key : {key}.. Creating.")
        else:
            self.tcatbal_filler = ds.from_doc(current)[28:]
        create = ds.to_doc(TCATBAL.wrap(key + "0" * 10 + "{" + self.tcatbal_filler))
        self.store.increment(
            ds.collection,
            key,
            {"tran_cat_bal": tran.num("DALYTRAN-AMT")},
            create=create,
            digits={"tran_cat_bal": MONEY_11},
        )

    def update_account_rec(self, tran: Rec) -> None:
        """2800-UPDATE-ACCOUNT-REC. Its INVALID KEY only sets reason 109, which nothing
        reads afterwards (ruling D-BAT-04): the transaction is still written."""
        amt = tran.num("DALYTRAN-AMT")
        cycle = "acct_curr_cyc_credit" if amt >= 0 else "acct_curr_cyc_debit"
        try:
            self.store.increment(
                self.ds["ACCTDAT"].collection,
                self.xref["XREF-ACCT-ID"],
                {"acct_curr_bal": amt, cycle: amt},
                digits={"acct_curr_bal": MONEY_12, cycle: MONEY_12},
            )
        except NotFound:
            pass

    def write_transaction_file(self, record: str) -> None:
        """2900-WRITE-TRANSACTION-FILE."""
        ds = self.ds["TRANSACT"]
        try:
            self.store.insert(ds.collection, record[:16], ds.to_doc(TRAN.wrap(record)))
        except DuplicateKey:
            self.abend("ERROR WRITING TO TRANSACTION FILE", "22")
        self.out.transactions.append(record)


class IntCalc(_Batch):
    """CBACT04C. Account updates (1050) happen when the account number changes, so the
    last account's interest is written as transactions but never added to its balance
    (ruling D-BAT-05: preserved, and its claim is reported as a partial)."""

    SCOPE = "INTCALC"

    def __init__(self, store: DocumentStore, now: datetime):
        super().__init__(store, now)
        self.acct, self.xref, self.disc = ACCOUNT.wrap(), XREF.wrap(), DISCGRP.wrap()
        self.tran = TRAN.wrap()
        self.tran.raw = " " * TRAN.length

    def run(self, parm_date: str) -> BatchResult:
        out = self.out
        out.sysout.append("START OF EXECUTION OF PROGRAM CBACT04C")
        ds = self.ds["TCATBALF"]
        last_acct, first_time, total_int, suffix = " " * 11, True, Decimal(0), 0
        claim, applying, wrote = "", False, False
        try:
            for _, doc in list(self.store.scan(ds.collection)):  # 1000-TCATBALF-GET-NEXT
                rec = TCATBAL.wrap(ds.from_doc(doc))
                out.sysout.append(rec.raw)
                acct_id = rec["TRANCAT-ACCT-ID"]
                if acct_id != last_acct:
                    if not first_time:
                        if applying:
                            self.update_account(total_int)
                            self.finish_claim(claim, wrote)
                            applying = False
                    first_time = False
                    total_int, last_acct = Decimal(0), acct_id
                    self.get_acct_data(acct_id)
                    self.get_xref_data(acct_id)
                    claim, wrote = f"{parm_date}:{acct_id}", False
                    applying = self.store.claim(self.SCOPE, claim, {})
                    if not applying:
                        out.duplicates.append(claim)
                rate = self.get_interest_rate(rec)
                if rate != 0:
                    with localcontext() as ctx:
                        ctx.prec = 60
                        monthly = fit(rec.num("TRAN-CAT-BAL") * rate / 1200, *MONEY_11)
                    total_int = fit(total_int + monthly, *MONEY_11)
                    suffix = (suffix + 1) % 10**6
                    if applying:
                        self.write_tx(parm_date, suffix, monthly)
                        wrote = True
        except BaseException as exc:
            if applying:
                self.finish_claim(claim, wrote, type(exc).__name__)
            if isinstance(exc, Abend):
                return out
            raise
        if applying:
            self.finish_claim(claim, wrote, "1050-UPDATE-ACCOUNT not performed (D-BAT-05)")
        out.sysout.append("END OF EXECUTION OF PROGRAM CBACT04C")
        return out

    def update_account(self, total_int: Decimal) -> None:
        """1050-UPDATE-ACCOUNT."""
        try:
            self.store.increment(
                self.ds["ACCTDAT"].collection,
                self.acct["ACCT-ID"],
                {"acct_curr_bal": total_int},
                sets={
                    "acct_curr_cyc_credit": Decimal("0.00"),
                    "acct_curr_cyc_debit": Decimal("0.00"),
                },
                digits={"acct_curr_bal": MONEY_12},
            )
        except NotFound:
            self.abend("ERROR RE-WRITING ACCOUNT FILE", "23")

    def get_acct_data(self, acct_id: str) -> None:
        """1100-GET-ACCT-DATA."""
        acct = self.read("ACCTDAT", acct_id)
        if acct is None:
            self.out.sysout.append(f"ACCOUNT NOT FOUND: {acct_id}")
            self.abend("ERROR READING ACCOUNT FILE", "23")
        self.acct = acct

    def get_xref_data(self, acct_id: str) -> None:
        """1110-GET-XREF-DATA: READ ... KEY IS FD-XREF-ACCT-ID (first card of the account)."""
        ds = self.ds["CXACAIX"]
        xref = next(
            (
                XREF.wrap(ds.from_doc(doc))
                for _, doc in self.store.scan(ds.collection)
                if f"{doc.get('xref_acct_id', 0):011d}" == acct_id
            ),
            None,
        )
        if xref is None:
            self.out.sysout.append(f"ACCOUNT NOT FOUND: {acct_id}")
            self.abend("ERROR READING XREF FILE", "23")
        self.xref = xref

    def get_interest_rate(self, rec: Rec) -> Decimal:
        """1200-GET-INTEREST-RATE, falling back to 1200-A-GET-DEFAULT-INT-RATE."""
        type_cat = rec["TRANCAT-TYPE-CD"] + rec["TRANCAT-CD"]
        disc = self.read("DISCGRP", self.acct["ACCT-GROUP-ID"] + type_cat)
        if disc is None:
            self.out.sysout += ["DISCLOSURE GROUP RECORD MISSING", "TRY WITH DEFAULT GROUP CODE"]
            disc = self.read("DISCGRP", "DEFAULT   " + type_cat)
            if disc is None:
                self.abend("ERROR READING DEFAULT DISCLOSURE GROUP", "23")
        self.disc = disc
        return disc.num("DIS-INT-RATE")

    def write_tx(self, parm_date: str, suffix: int, monthly: Decimal) -> None:
        """1300-B-WRITE-TX."""
        t = self.tran
        t["TRAN-ID"] = parm_date.ljust(10)[:10] + f"{suffix:06d}"
        t["TRAN-TYPE-CD"] = "01"
        t["TRAN-CAT-CD"] = Decimal(5)
        t["TRAN-SOURCE"] = "System"
        desc = "Int. for a/c " + self.acct["ACCT-ID"]
        t.put("TRAN-DESC", desc + t["TRAN-DESC"][len(desc) :])  # STRING does not pad
        t["TRAN-AMT"] = monthly
        t["TRAN-MERCHANT-ID"] = Decimal(0)
        t["TRAN-MERCHANT-NAME"] = " "
        t["TRAN-MERCHANT-CITY"] = " "
        t["TRAN-MERCHANT-ZIP"] = " "
        t["TRAN-CARD-NUM"] = self.xref["XREF-CARD-NUM"]
        t["TRAN-ORIG-TS"] = self.db2_ts
        t["TRAN-PROC-TS"] = self.db2_ts
        ds = self.ds["TRANSACT"]
        try:
            self.store.insert(ds.collection, t["TRAN-ID"], ds.to_doc(t))
        except DuplicateKey:
            self.abend("ERROR WRITING TRANSACTION RECORD", "22")
        self.out.transactions.append(t.raw)
