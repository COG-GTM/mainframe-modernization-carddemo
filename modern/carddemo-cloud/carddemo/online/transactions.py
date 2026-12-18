"""COTRN01C (view, CT01), COTRN02C (add, CT02) and COBIL00C (bill payment, CB00)."""

from __future__ import annotations

from decimal import Decimal

from ..cics import DFHGREEN, Task
from ..cobol import (
    HIGH,
    LOW,
    N,
    X,
    edit,
    encode_zoned,
    fit,
    is_blank,
    is_numeric,
    move_to_numeric,
    numval,
)
from ..copybooks import ACCOUNT, TRAN, XREF, commarea_with
from ..dates import csutldtc
from .base import INVALID_KEY, SimpleProgram

AMT_PIC = "+99999999.99"


def _tran_ext(prefix: str):
    return commarea_with(
        f"CARDDEMO-COMMAREA + CDEMO-{prefix}-INFO",
        X(f"CDEMO-{prefix}-TRNID-FIRST", 16),
        X(f"CDEMO-{prefix}-TRNID-LAST", 16),
        N(f"CDEMO-{prefix}-PAGE-NUM", 8),
        X(f"CDEMO-{prefix}-NEXT-PAGE-FLG", 1, "N"),
        X(f"CDEMO-{prefix}-TRN-SEL-FLG", 1),
        X(f"CDEMO-{prefix}-TRN-SELECTED", 16),
    )


class _TranProgram(SimpleProgram):
    PREFIX = ""
    SELECTED_INTO = ""
    CURSOR = "ACTIDIN"  # the key field the MOVE -1 TO xxxL statements mostly point at

    def __init__(self, t: Task):
        super().__init__(t)
        self.tran = TRAN.wrap()

    def main_para(self) -> None:
        self.enter()
        if self.ca["CDEMO-PGM-CONTEXT"] != "1":
            self.ca["CDEMO-PGM-CONTEXT"] = 1
            self.map.low()
            self.map.cursor[self.CURSOR] = -1
            selected = self.ca[f"CDEMO-{self.PREFIX}-TRN-SELECTED"]
            if not is_blank(selected):
                self.map[self.SELECTED_INTO] = selected
                self.process_enter_key()
            self.send_screen()
        else:
            self.receive_screen()
            aid = self.t.eibaid
            if aid == "ENTER":
                self.process_enter_key()
            elif aid == "PF3":
                self.back_to("COMEN01C")
            elif aid == "PF4":
                self.clear_current_screen()
            elif aid == "PF5" and self.pf5():
                pass
            else:
                self.fail(INVALID_KEY)
        self.common_return()

    def pf5(self) -> bool:
        return False

    def process_enter_key(self) -> None:
        raise NotImplementedError

    def clear_current_screen(self) -> None:
        self.initialize_all_fields()
        self.send_screen()

    def initialize_all_fields(self) -> None:
        raise NotImplementedError

    # TRANSACT browse to the highest key, shared by ADD-TRANSACTION and bill payment
    def last_tran_id(self) -> None:
        self.tran["TRAN-ID"] = HIGH
        resp = self.t.files.startbr("TRANSACT", self.tran["TRAN-ID"])
        if resp == 13:
            self.fail("Transaction ID NOT found...", self.CURSOR)
        elif resp != 0:
            self.fail("Unable to lookup Transaction...", self.CURSOR)
        resp, raw = self.t.files.readprev("TRANSACT")
        if raw is not None:
            self.tran = TRAN.wrap(raw)
        if resp == 20:
            self.tran["TRAN-ID"] = "0" * 16
        elif resp not in (0, 15):
            self.fail("Unable to lookup Transaction...", self.CURSOR)
        self.t.files.endbr("TRANSACT")

    def next_tran_id(self) -> str:
        n = Decimal(move_to_numeric(self.tran["TRAN-ID"], 16)) + 1
        return encode_zoned(fit(n, 16, 0, False), 16, 0, False)


class COTRN01C(_TranProgram):
    PGM, TRAN, MAP, PREFIX, SELECTED_INTO = "COTRN01C", "CT01", "COTRN1A", "CT01", "TRNIDIN"
    LAYOUT = _tran_ext("CT01")
    CURSOR = "TRNIDIN"
    FIELDS = (
        "TRNID",
        "CARDNUM",
        "TTYPCD",
        "TCATCD",
        "TRNSRC",
        "TRNAMT",
        "TDESC",
        "TORIGDT",
        "TPROCDT",
        "MID",
        "MNAME",
        "MCITY",
        "MZIP",
    )

    def pf5(self) -> bool:
        self.ca["CDEMO-TO-PROGRAM"] = "COTRN00C"
        self.return_to_prev_screen()
        return True

    def process_enter_key(self) -> None:
        self.map.cursor["TRNIDIN"] = -1  # both branches of the EVALUATE
        if is_blank(self.map["TRNIDIN"]):
            self.fail("Tran ID can NOT be empty...", self.CURSOR)
        if not self.err:
            for f in self.FIELDS:
                self.map[f] = " "
            self.tran["TRAN-ID"] = self.map["TRNIDIN"]
            self.read_transact_file()
        if not self.err:
            r, m = self.tran, self.map
            m["TRNID"] = r["TRAN-ID"]
            m["CARDNUM"] = r["TRAN-CARD-NUM"]
            m["TTYPCD"] = r["TRAN-TYPE-CD"]
            m["TCATCD"] = r["TRAN-CAT-CD"]
            m["TRNSRC"] = r["TRAN-SOURCE"]
            m["TRNAMT"] = edit(r.num("TRAN-AMT"), AMT_PIC)
            m["TDESC"] = r["TRAN-DESC"]
            m["TORIGDT"] = r["TRAN-ORIG-TS"]
            m["TPROCDT"] = r["TRAN-PROC-TS"]
            m["MID"] = r["TRAN-MERCHANT-ID"]
            m["MNAME"] = r["TRAN-MERCHANT-NAME"]
            m["MCITY"] = r["TRAN-MERCHANT-CITY"]
            m["MZIP"] = r["TRAN-MERCHANT-ZIP"]
            self.send_screen()

    def read_transact_file(self) -> None:
        resp, raw = self.t.files.read("TRANSACT", self.tran["TRAN-ID"], update=True)
        if raw is not None:
            self.tran = TRAN.wrap(raw)
        if resp == 13:
            self.fail("Transaction ID NOT found...", self.CURSOR)
        elif resp not in (0,):
            self.fail("Unable to lookup Transaction...", self.CURSOR)

    def initialize_all_fields(self) -> None:
        self.map.cursor[self.CURSOR] = -1
        for f in ("TRNIDIN",) + self.FIELDS:
            self.map[f] = " "
        self.message = ""


class COTRN02C(_TranProgram):
    PGM, TRAN, MAP, PREFIX, SELECTED_INTO = "COTRN02C", "CT02", "COTRN2A", "CT02", "CARDNIN"
    LAYOUT = _tran_ext("CT02")
    DATA = (
        ("TTYPCD", "Type CD"),
        ("TCATCD", "Category CD"),
        ("TRNSRC", "Source"),
        ("TDESC", "Description"),
        ("TRNAMT", "Amount"),
        ("TORIGDT", "Orig Date"),
        ("TPROCDT", "Proc Date"),
        ("MID", "Merchant ID"),
        ("MNAME", "Merchant Name"),
        ("MCITY", "Merchant City"),
        ("MZIP", "Merchant Zip"),
    )

    def __init__(self, t: Task):
        super().__init__(t)
        self.xref = XREF.wrap()

    def pf5(self) -> bool:
        self.copy_last_tran_data()
        return True

    def send_screen(self) -> None:
        """SEND-TRNADD-SCREEN ends the task: it issues RETURN TRANSID right after the SEND."""
        super().send_screen()
        self.common_return()

    def process_enter_key(self) -> None:
        self.validate_input_key_fields()
        self.validate_input_data_fields()
        c = self.map["CONFIRM"]
        if c in ("Y", "y"):
            self.add_transaction()
        elif c in ("N", "n", " ", LOW):
            self.fail("Confirm to add this transaction...", "CONFIRM")
        else:
            self.fail("Invalid value. Valid values are (Y/N)...", "CONFIRM")

    def validate_input_key_fields(self) -> None:
        m = self.map
        if not is_blank(m["ACTIDIN"]):
            if not is_numeric(m["ACTIDIN"]):
                self.fail("Account ID must be Numeric...", self.CURSOR)
            acct = encode_zoned(numval(m["ACTIDIN"]), 11, 0, False)
            self.xref.put("XREF-ACCT-ID", acct)
            m["ACTIDIN"] = acct
            self.read_cxacaix_file()
            m["CARDNIN"] = self.xref["XREF-CARD-NUM"]
        elif not is_blank(m["CARDNIN"]):
            if not is_numeric(m["CARDNIN"]):
                self.fail("Card Number must be Numeric...", "CARDNIN")
            card = encode_zoned(numval(m["CARDNIN"]), 16, 0, False)
            self.xref["XREF-CARD-NUM"] = card
            m["CARDNIN"] = card
            self.read_ccxref_file()
            m["ACTIDIN"] = self.xref["XREF-ACCT-ID"]
        else:
            self.fail("Account or Card Number must be entered...", self.CURSOR)

    def validate_input_data_fields(self) -> None:
        m = self.map
        if self.err:
            for f, _ in self.DATA:
                m[f] = " "
        for f, label in self.DATA:
            if is_blank(m[f]):
                self.fail(f"{label} can NOT be empty...", f)
                break
        if not is_numeric(m["TTYPCD"]):
            self.fail("Type CD must be Numeric...", "TTYPCD")
        elif not is_numeric(m["TCATCD"]):
            self.fail("Category CD must be Numeric...", "TCATCD")
        amt = m["TRNAMT"]
        if (
            amt[0] not in "-+"
            or not is_numeric(amt[1:9])
            or amt[9] != "."
            or not is_numeric(amt[10:12])
        ):
            self.fail("Amount should be in format -99999999.99", "TRNAMT")
        for f, label in (("TORIGDT", "Orig Date"), ("TPROCDT", "Proc Date")):
            d = m[f]
            if (
                not is_numeric(d[0:4])
                or d[4] != "-"
                or not is_numeric(d[5:7])
                or d[7] != "-"
                or not is_numeric(d[8:10])
            ):
                self.fail(f"{label} should be in format YYYY-MM-DD", f)
        m["TRNAMT"] = edit(fit(numval(m["TRNAMT"], currency=True), 11, 2), AMT_PIC)
        for f, label in (("TORIGDT", "Orig Date"), ("TPROCDT", "Proc Date")):
            sev, msg = csutldtc(self.t.ceedays, m[f])
            if sev != "0000" and msg != "2513":
                self.fail(f"{label} - Not a valid date...", f)
        if not is_numeric(m["MID"]):
            self.fail("Merchant ID must be Numeric...", "MID")

    def add_transaction(self) -> None:
        m = self.map
        self.last_tran_id()
        tran_id = self.next_tran_id()
        self.tran.initialize()
        r = self.tran
        r["TRAN-ID"] = tran_id
        r["TRAN-TYPE-CD"] = m["TTYPCD"]
        r.put("TRAN-CAT-CD", move_to_numeric(m["TCATCD"], 4))
        r["TRAN-SOURCE"] = m["TRNSRC"]
        r["TRAN-DESC"] = m["TDESC"]
        r["TRAN-AMT"] = fit(numval(m["TRNAMT"], currency=True), 11, 2)
        r["TRAN-CARD-NUM"] = m["CARDNIN"]
        r.put("TRAN-MERCHANT-ID", move_to_numeric(m["MID"], 9))
        r["TRAN-MERCHANT-NAME"] = m["MNAME"]
        r["TRAN-MERCHANT-CITY"] = m["MCITY"]
        r["TRAN-MERCHANT-ZIP"] = m["MZIP"]
        r["TRAN-ORIG-TS"] = m["TORIGDT"]
        r["TRAN-PROC-TS"] = m["TPROCDT"]
        self.write_transact_file()

    def copy_last_tran_data(self) -> None:
        self.validate_input_key_fields()
        self.last_tran_id()
        if not self.err:
            r, m = self.tran, self.map
            m["TTYPCD"] = r["TRAN-TYPE-CD"]
            m["TCATCD"] = r["TRAN-CAT-CD"]
            m["TRNSRC"] = r["TRAN-SOURCE"]
            m["TRNAMT"] = edit(r.num("TRAN-AMT"), AMT_PIC)
            m["TDESC"] = r["TRAN-DESC"]
            m["TORIGDT"] = r["TRAN-ORIG-TS"]
            m["TPROCDT"] = r["TRAN-PROC-TS"]
            m["MID"] = r["TRAN-MERCHANT-ID"]
            m["MNAME"] = r["TRAN-MERCHANT-NAME"]
            m["MCITY"] = r["TRAN-MERCHANT-CITY"]
            m["MZIP"] = r["TRAN-MERCHANT-ZIP"]
        self.process_enter_key()

    def read_cxacaix_file(self) -> None:
        resp, raw = self.t.files.read("CXACAIX", self.xref["XREF-ACCT-ID"])
        if raw is not None:
            self.xref = XREF.wrap(raw)
        if resp == 13:
            self.fail("Account ID NOT found...", self.CURSOR)
        elif resp != 0:
            self.fail("Unable to lookup Acct in XREF AIX file...", self.CURSOR)

    def read_ccxref_file(self) -> None:
        resp, raw = self.t.files.read("CCXREF", self.xref["XREF-CARD-NUM"])
        if raw is not None:
            self.xref = XREF.wrap(raw)
        if resp == 13:
            self.fail("Card Number NOT found...", "CARDNIN")
        elif resp != 0:
            self.fail("Unable to lookup Card # in XREF file...", "CARDNIN")

    def write_transact_file(self) -> None:
        resp = self.t.files.write("TRANSACT", self.tran.raw)
        if resp == 0:
            self.initialize_all_fields()
            self.map.color["ERRMSG"] = DFHGREEN
            tid = self.tran["TRAN-ID"].split(" ")[0]
            self.message = f"Transaction added successfully.  Your Tran ID is {tid}."
            self.send_screen()
        elif resp in (14, 15):
            self.fail("Tran ID already exist...", self.CURSOR)
        else:
            self.fail("Unable to Add Transaction...", self.CURSOR)

    def initialize_all_fields(self) -> None:
        self.map.cursor[self.CURSOR] = -1
        for f in ("ACTIDIN", "CARDNIN", *(f for f, _ in self.DATA), "CONFIRM"):
            self.map[f] = " "
        self.message = ""


class COBIL00C(_TranProgram):
    PGM, TRAN, MAP, PREFIX, SELECTED_INTO = "COBIL00C", "CB00", "COBIL0A", "CB00", "ACTIDIN"
    LAYOUT = _tran_ext("CB00")

    def __init__(self, t: Task):
        super().__init__(t)
        self.acct = ACCOUNT.wrap()
        self.xref = XREF.wrap()

    def process_enter_key(self) -> None:
        m = self.map
        conf_pay = False
        if is_blank(m["ACTIDIN"]):
            self.fail("Acct ID can NOT be empty...", self.CURSOR)
        if not self.err:
            acct_id = move_to_numeric(m["ACTIDIN"], 11)
            self.acct.put("ACCT-ID", acct_id)
            self.xref.put("XREF-ACCT-ID", acct_id)
            c = m["CONFIRM"]
            if c in ("Y", "y"):
                conf_pay = True
                self.read_acctdat_file()
            elif c in ("N", "n"):
                self.clear_current_screen()
                self.err = True
            elif c in (" ", LOW):
                self.read_acctdat_file()
            else:
                self.fail("Invalid value. Valid values are (Y/N)...", "CONFIRM")
            m["CURBAL"] = edit(self.acct.num("ACCT-CURR-BAL"), "+9999999999.99")
        if not self.err:
            if self.acct.num("ACCT-CURR-BAL") <= 0 and not is_blank(m["ACTIDIN"]):
                self.fail("You have nothing to pay...", self.CURSOR)
        if not self.err:
            if conf_pay:
                self.pay_current_balance()
            else:
                self.message = "Confirm to make a bill payment..."
                self.map.cursor["CONFIRM"] = -1
            self.send_screen()

    def pay_current_balance(self) -> None:
        """The CONF-PAY-YES branch: write the payment transaction, then reduce the balance."""
        self.read_cxacaix_file()
        self.last_tran_id()
        tran_id = self.next_tran_id()
        self.tran.initialize()
        r = self.tran
        r["TRAN-ID"] = tran_id
        r["TRAN-TYPE-CD"] = "02"
        r["TRAN-CAT-CD"] = 2
        r["TRAN-SOURCE"] = "POS TERM"
        r["TRAN-DESC"] = "BILL PAYMENT - ONLINE"
        r["TRAN-AMT"] = fit(self.acct.num("ACCT-CURR-BAL"), 11, 2)
        r["TRAN-CARD-NUM"] = self.xref["XREF-CARD-NUM"]
        r["TRAN-MERCHANT-ID"] = 999999999
        r["TRAN-MERCHANT-NAME"] = "BILL PAYMENT"
        r["TRAN-MERCHANT-CITY"] = "N/A"
        r["TRAN-MERCHANT-ZIP"] = "N/A"
        ts = self.t.now.strftime("%Y-%m-%d %H:%M:%S") + ".000000"
        r["TRAN-ORIG-TS"] = ts
        r["TRAN-PROC-TS"] = ts
        self.write_transact_file()
        self.acct["ACCT-CURR-BAL"] = fit(self.acct.num("ACCT-CURR-BAL") - r.num("TRAN-AMT"), 12, 2)
        self.update_acctdat_file()

    def read_acctdat_file(self) -> None:
        resp, raw = self.t.files.read("ACCTDAT", self.acct["ACCT-ID"], update=True)
        if raw is not None:
            self.acct = ACCOUNT.wrap(raw)
        if resp == 13:
            self.fail("Account ID NOT found...", self.CURSOR)
        elif resp != 0:
            self.fail("Unable to lookup Account...", self.CURSOR)

    def update_acctdat_file(self) -> None:
        resp = self.t.files.rewrite("ACCTDAT", self.acct.raw)
        if resp == 13:
            self.fail("Account ID NOT found...", self.CURSOR)
        elif resp != 0:
            self.fail("Unable to Update Account...", self.CURSOR)

    def read_cxacaix_file(self) -> None:
        resp, raw = self.t.files.read("CXACAIX", self.xref["XREF-ACCT-ID"])
        if raw is not None:
            self.xref = XREF.wrap(raw)
        if resp == 13:
            self.fail("Account ID NOT found...", self.CURSOR)
        elif resp != 0:
            self.fail("Unable to lookup XREF AIX file...", self.CURSOR)

    def write_transact_file(self) -> None:
        resp = self.t.files.write("TRANSACT", self.tran.raw)
        if resp == 0:
            self.initialize_all_fields()
            self.map.color["ERRMSG"] = DFHGREEN
            tid = self.tran["TRAN-ID"].split(" ")[0]
            self.message = f"Payment successful.  Your Transaction ID is {tid}."
            self.send_screen()
        elif resp in (14, 15):
            self.fail("Tran ID already exist...", self.CURSOR)
        else:
            self.fail("Unable to Add Bill pay Transaction...", self.CURSOR)

    def initialize_all_fields(self) -> None:
        self.map.cursor[self.CURSOR] = -1
        for f in ("ACTIDIN", "CURBAL", "CONFIRM"):
            self.map[f] = " "
        self.message = ""


def run_cotrn01c(t: Task) -> None:
    COTRN01C(t).main_para()


def run_cotrn02c(t: Task) -> None:
    COTRN02C(t).main_para()


def run_cobil00c(t: Task) -> None:
    COBIL00C(t).main_para()
