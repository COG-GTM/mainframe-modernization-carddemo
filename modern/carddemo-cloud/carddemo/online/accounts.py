"""COACTVWC (CAVW): account view."""

from __future__ import annotations

import json
import string
from datetime import date
from pathlib import Path

from ..cics import (
    DFHBMASB,
    DFHBMDAR,
    DFHBMFSE,
    DFHBMPRF,
    DFHDFCOL,
    DFHNEUTR,
    DFHRED,
    LOW,
    NORMAL,
    NOTFND,
    Task,
)
from ..cobol import (
    F,
    G,
    Layout,
    N,
    S,
    X,
    check_numval,
    display_int,
    edit,
    fit,
    is_blank,
    is_numeric,
    move_to_numeric,
    numdisp,
    numval,
)
from ..copybooks import ACCOUNT, CUSTOMER, XREF
from ..dates import csutldtc
from .ccard import CcardProgram, file_error_message, resp_x

PROMPT_FOR_INPUT = "Enter or update id of account to display"
MONEY_PIC = "+ZZZ,ZZZ,ZZZ.99"


class COACTVWC(CcardProgram):
    PGM, TRAN, MAPSET, MAP = "COACTVWC", "CAVW", "COACTVW", "CACTVWA"

    def __init__(self, t: Task):
        super().__init__(t)
        self.acct_flag = " "  # WS-EDIT-ACCT-FLAG: '0' not ok, '1' valid, ' ' blank
        self.cc_acct_id = " " * 11
        self.info_msg = ""
        self.found_acct = self.found_cust = False
        self.acct, self.cust, self.xref = ACCOUNT.wrap(), CUSTOMER.wrap(), XREF.wrap()

    def main(self) -> None:
        self.load_commarea()
        if self.aid not in ("ENTER", "PF3"):
            self.aid = "ENTER"
        ctx = self.ca["CDEMO-PGM-CONTEXT"]
        if self.aid == "PF3":
            self.pf3_exit()
        elif ctx == "0":
            self.send_map()
        elif ctx == "1":
            self.process_inputs()
            if not self.input_error:
                self.read_acct()
            self.send_map()
        else:
            self.send_plain_text("UNEXPECTED DATA SCENARIO")
        self.common_return()

    # 1000-SEND-MAP
    def send_map(self) -> None:
        m = self.map
        m.low()
        self.t.header(m, self.TRAN, self.PGM)
        self.setup_screen_vars()
        self.setup_screen_attrs()
        self.ca["CDEMO-PGM-CONTEXT"] = 1
        self.t.send_map(m, ("CURSOR", "ERASE", "FREEKB"))

    def setup_screen_vars(self) -> None:
        m = self.map
        if self.t.eibcalen == 0:
            self.info_msg = PROMPT_FOR_INPUT
        else:
            m["ACCTSID"] = LOW if self.acct_flag == " " else self.cc_acct_id
            if self.found_acct or self.found_cust:
                a = self.acct
                m["ACSTTUS"] = a["ACCT-ACTIVE-STATUS"]
                m["ACURBAL"] = edit(a.num("ACCT-CURR-BAL"), MONEY_PIC)
                m["ACRDLIM"] = edit(a.num("ACCT-CREDIT-LIMIT"), MONEY_PIC)
                m["ACSHLIM"] = edit(a.num("ACCT-CASH-CREDIT-LIMIT"), MONEY_PIC)
                m["ACRCYCR"] = edit(a.num("ACCT-CURR-CYC-CREDIT"), MONEY_PIC)
                m["ACRCYDB"] = edit(a.num("ACCT-CURR-CYC-DEBIT"), MONEY_PIC)
                m["ADTOPEN"] = a["ACCT-OPEN-DATE"]
                m["AEXPDT"] = a["ACCT-EXPIRAION-DATE"]
                m["AREISDT"] = a["ACCT-REISSUE-DATE"]
                m["AADDGRP"] = a["ACCT-GROUP-ID"]
            if self.found_cust:
                c = self.cust
                ssn = c["CUST-SSN"]
                m["ACSTNUM"] = c["CUST-ID"]
                m["ACSTSSN"] = f"{ssn[0:3]}-{ssn[3:5]}-{ssn[5:9]}"
                m["ACSTFCO"] = c["CUST-FICO-CREDIT-SCORE"]
                m["ACSTDOB"] = c["CUST-DOB-YYYY-MM-DD"]
                m["ACSFNAM"] = c["CUST-FIRST-NAME"]
                m["ACSMNAM"] = c["CUST-MIDDLE-NAME"]
                m["ACSLNAM"] = c["CUST-LAST-NAME"]
                m["ACSADL1"] = c["CUST-ADDR-LINE-1"]
                m["ACSADL2"] = c["CUST-ADDR-LINE-2"]
                m["ACSCITY"] = c["CUST-ADDR-LINE-3"]
                m["ACSSTTE"] = c["CUST-ADDR-STATE-CD"]
                m["ACSZIPC"] = c["CUST-ADDR-ZIP"]
                m["ACSCTRY"] = c["CUST-ADDR-COUNTRY-CD"]
                m["ACSPHN1"] = c["CUST-PHONE-NUM-1"]
                m["ACSPHN2"] = c["CUST-PHONE-NUM-2"]
                m["ACSGOVT"] = c["CUST-GOVT-ISSUED-ID"]
                m["ACSEFTC"] = c["CUST-EFT-ACCOUNT-ID"]
                m["ACSPFLG"] = c["CUST-PRI-CARD-HOLDER-IND"]
        if not self.info_msg.strip(" " + LOW):
            self.info_msg = PROMPT_FOR_INPUT
        m["ERRMSG"] = self.return_msg
        m["INFOMSG"] = self.info_msg

    def setup_screen_attrs(self) -> None:
        m = self.map
        m.attr["ACCTSID"] = DFHBMFSE
        m.cursor["ACCTSID"] = -1
        m.color["ACCTSID"] = DFHDFCOL
        if self.acct_flag == "0":
            m.color["ACCTSID"] = DFHRED
        if self.acct_flag == " " and self.ca["CDEMO-PGM-CONTEXT"] == "1":
            m["ACCTSID"] = "*"
            m.color["ACCTSID"] = DFHRED
        m.color["INFOMSG"] = DFHNEUTR

    # 2000-PROCESS-INPUTS
    def process_inputs(self) -> None:
        self.t.receive(self.map)
        self.edit_map_inputs()

    def edit_map_inputs(self) -> None:
        self.acct_flag = "1"
        v = self.map["ACCTSID"]
        self.cc_acct_id = LOW * 11 if v in ("*" + " " * 10, " " * 11) else v
        self.edit_account()
        if self.acct_flag == " ":
            self.return_msg = "No input received"

    def edit_account(self) -> None:
        self.acct_flag = "0"
        cc = self.cc_acct_id
        if cc in (LOW * 11, " " * 11):
            self.input_error = True
            self.acct_flag = " "
            if not self.return_msg:
                self.return_msg = "Account number not provided"
            self.ca["CDEMO-ACCT-ID"] = 0
            return
        if not is_numeric(cc) or cc == "0" * 11:
            self.input_error = True
            if not self.return_msg:
                self.return_msg = "Account Filter must  be a non-zero 11 digit number"
            self.ca["CDEMO-ACCT-ID"] = 0
            return
        self.ca.put("CDEMO-ACCT-ID", cc)
        self.acct_flag = "1"

    # 9000-READ-ACCT
    def read_acct(self) -> None:
        self.info_msg = ""
        self.rid_acct = self.ca["CDEMO-ACCT-ID"]
        self.getcardxref_byacct()
        if self.acct_flag == "0":
            return
        self.getacctdata_byacct()
        self.rid_cust = self.ca["CDEMO-CUST-ID"]
        self.getcustdata_bycust()

    def _not_found(self, text: str) -> None:
        self.input_error = True
        if not self.return_msg:
            self.return_msg = text[:75]

    def getcardxref_byacct(self) -> None:
        resp, raw = self.t.files.read("CXACAIX", self.rid_acct)
        if resp == 0 and raw is not None:
            self.xref = XREF.wrap(raw)
            self.ca.put("CDEMO-CUST-ID", self.xref["XREF-CUST-ID"])
            self.ca.put("CDEMO-CARD-NUM", self.xref["XREF-CARD-NUM"])
        elif resp == 13:
            self.acct_flag = "0"
            self._not_found(
                f"Account:{self.rid_acct} not found in Cross ref file.  Resp:"
                f"{resp_x(resp)} Reas:{resp_x(0)}"
            )
        else:
            self.input_error = True
            self.acct_flag = "0"
            self.return_msg = file_error_message("READ", "CXACAIX", resp)

    def getacctdata_byacct(self) -> None:
        resp, raw = self.t.files.read("ACCTDAT", self.rid_acct)
        if resp == 0 and raw is not None:
            self.acct = ACCOUNT.wrap(raw)
            self.found_acct = True
        elif resp == 13:
            self.acct_flag = "0"
            self._not_found(
                f"Account:{self.rid_acct} not found in Acct Master file.Resp:"
                f"{resp_x(resp)} Reas:{resp_x(0)}"
            )
        else:
            self.input_error = True
            self.acct_flag = "0"
            self.return_msg = file_error_message("READ", "ACCTDAT", resp)

    def getcustdata_bycust(self) -> None:
        resp, raw = self.t.files.read("CUSTDAT", self.rid_cust)
        if resp == 0 and raw is not None:
            self.cust = CUSTOMER.wrap(raw)
            self.found_cust = True
        elif resp == 13:
            self._not_found(
                f"CustId:{self.rid_cust} not found in customer master.Resp: "
                f"{resp_x(resp)} REAS:{resp_x(0)}"
            )
        else:
            self.input_error = True
            self.return_msg = file_error_message("READ", "CUSTDAT", resp)


def run_coactvwc(t: Task) -> None:
    COACTVWC(t).main()


# --------------------------------------------------------------------------- COACTUPC
LOOKUPS = json.loads((Path(__file__).parents[1] / "contracts" / "lookups.json").read_text())
GENERAL_PURPOSE_AREA_CODES = frozenset(LOOKUPS["VALID-GENERAL-PURP-CODE"])
US_STATE_CODES = frozenset(LOOKUPS["VALID-US-STATE-CODE"])
US_STATE_ZIP2_COMBOS = frozenset(LOOKUPS["VALID-US-STATE-ZIP-CD2-COMBO"])
ALPHA_TO_SPACE = str.maketrans(dict.fromkeys(string.ascii_letters, " "))
TO_UPPER = str.maketrans(string.ascii_lowercase, string.ascii_uppercase)
TO_LOWER = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)


def _acup_details(side: str) -> F:
    """ACUP-OLD-DETAILS / ACUP-NEW-DETAILS of WS-THIS-PROGCOMMAREA."""
    a = f"ACUP-{side}-"
    acct: list[F] = [
        X(a + "ACCT-ID-X", 11),
        N(a + "ACCT-ID", 11, redefines=a + "ACCT-ID-X"),
        X(a + "ACTIVE-STATUS", 1),
    ]
    for n in ("CURR-BAL", "CREDIT-LIMIT", "CASH-CREDIT-LIMIT"):
        acct += [X(a + n, 12), S(a + n + "-N", 12, 2, redefines=a + n)]
    for n, part in (("OPEN-DATE", "OPEN"), ("EXPIRAION-DATE", "EXP"), ("REISSUE-DATE", "REISSUE")):
        acct += [
            X(a + n, 8),
            G(
                a + n + "-PARTS",
                X(f"{a}{part}-YEAR", 4),
                X(f"{a}{part}-MON", 2),
                X(f"{a}{part}-DAY", 2),
                redefines=a + n,
            ),
        ]
    for n in ("CURR-CYC-CREDIT", "CURR-CYC-DEBIT"):
        acct += [X(a + n, 12), S(a + n + "-N", 12, 2, redefines=a + n)]
    acct.append(X(a + "GROUP-ID", 10))
    c = a + "CUST-"
    cust: list[F] = [X(c + "ID-X", 9), N(c + "ID", 9, redefines=c + "ID-X")]
    cust += [X(c + n, 25) for n in ("FIRST-NAME", "MIDDLE-NAME", "LAST-NAME")]
    cust += [X(f"{c}ADDR-LINE-{i}", 50) for i in (1, 2, 3)]
    cust += [X(c + "ADDR-STATE-CD", 2), X(c + "ADDR-COUNTRY-CD", 3), X(c + "ADDR-ZIP", 10)]
    for i in (1, 2):
        ph = f"{c}PHONE-NUM-{i}"
        cust += [
            X(ph, 15),
            G(
                ph + "-X",
                X("FILLER", 1),
                X(ph + "A", 3),
                X("FILLER", 1),
                X(ph + "B", 3),
                X("FILLER", 1),
                X(ph + "C", 4),
                X("FILLER", 2),
                redefines=ph,
            ),
        ]
    if side == "OLD":
        cust.append(X(c + "SSN-X", 9))
    else:
        cust.append(G(c + "SSN-X", X(c + "SSN-1", 3), X(c + "SSN-2", 2), X(c + "SSN-3", 4)))
    cust += [
        N(c + "SSN", 9, redefines=c + "SSN-X"),
        X(c + "GOVT-ISSUED-ID", 20),
        X(c + "DOB-YYYY-MM-DD", 8),
        G(
            c + "DOB-PARTS",
            X(c + "DOB-YEAR", 4),
            X(c + "DOB-MON", 2),
            X(c + "DOB-DAY", 2),
            redefines=c + "DOB-YYYY-MM-DD",
        ),
        X(c + "EFT-ACCOUNT-ID", 10),
        X(c + "PRI-HOLDER-IND", 1),
        X(c + "FICO-SCORE-X", 3),
        N(c + "FICO-SCORE", 3, redefines=c + "FICO-SCORE-X"),
    ]
    return G(f"ACUP-{side}-DETAILS", G(a + "ACCT-DATA", *acct), G(a + "CUST-DATA", *cust))


ACUP = Layout(
    "WS-THIS-PROGCOMMAREA (COACTUPC)",
    X("ACUP-CHANGE-ACTION", 1),
    _acup_details("OLD"),
    _acup_details("NEW"),
)

ACCT_UPDATE = Layout(
    "ACCT-UPDATE-RECORD (COACTUPC)",
    N("ACCT-UPDATE-ID", 11),
    X("ACCT-UPDATE-ACTIVE-STATUS", 1),
    S("ACCT-UPDATE-CURR-BAL", 12, 2),
    S("ACCT-UPDATE-CREDIT-LIMIT", 12, 2),
    S("ACCT-UPDATE-CASH-CREDIT-LIMIT", 12, 2),
    X("ACCT-UPDATE-OPEN-DATE", 10),
    X("ACCT-UPDATE-EXPIRAION-DATE", 10),
    X("ACCT-UPDATE-REISSUE-DATE", 10),
    S("ACCT-UPDATE-CURR-CYC-CREDIT", 12, 2),
    S("ACCT-UPDATE-CURR-CYC-DEBIT", 12, 2),
    X("ACCT-UPDATE-GROUP-ID", 10),
    X("FILLER", 188),
)

# WS-INFO-MSG (X(40)) / WS-RETURN-MSG (X(75)) condition values
FOUND_ACCOUNT_DATA = "Details of selected account shown above"
PROMPT_FOR_SEARCH_KEYS = "Enter or update id of account to update"
PROMPT_FOR_CHANGES = "Update account details presented above."
PROMPT_FOR_CONFIRMATION = "Changes validated.Press F5 to save"
CONFIRM_UPDATE_SUCCESS = "Changes committed to database"
INFORM_FAILURE = "Changes unsuccessful. Please try again"
PROMPT_FOR_ACCT = "Account number not provided"
NO_SEARCH_CRITERIA_RECEIVED = "No input received"
NO_CHANGES_DETECTED = "No change detected with respect to values fetched."
COULD_NOT_LOCK_ACCT = "Could not lock account record for update"
COULD_NOT_LOCK_CUST = "Could not lock customer record for update"
DATA_WAS_CHANGED = "Record changed by some one else. Please review"
LOCKED_BUT_UPDATE_FAILED = "Update of record failed"

# 1100-RECEIVE-MAP: map field -> ACUP-NEW-* item, in paragraph order
_RECEIVED = (
    ("ACSTTUS", "ACTIVE-STATUS"),
    ("ACRDLIM", "CREDIT-LIMIT"),
    ("ACSHLIM", "CASH-CREDIT-LIMIT"),
    ("ACURBAL", "CURR-BAL"),
    ("ACRCYCR", "CURR-CYC-CREDIT"),
    ("ACRCYDB", "CURR-CYC-DEBIT"),
    ("OPNYEAR", "OPEN-YEAR"),
    ("OPNMON", "OPEN-MON"),
    ("OPNDAY", "OPEN-DAY"),
    ("EXPYEAR", "EXP-YEAR"),
    ("EXPMON", "EXP-MON"),
    ("EXPDAY", "EXP-DAY"),
    ("RISYEAR", "REISSUE-YEAR"),
    ("RISMON", "REISSUE-MON"),
    ("RISDAY", "REISSUE-DAY"),
    ("AADDGRP", "GROUP-ID"),
    ("ACSTNUM", "CUST-ID-X"),
    ("ACTSSN1", "CUST-SSN-1"),
    ("ACTSSN2", "CUST-SSN-2"),
    ("ACTSSN3", "CUST-SSN-3"),
    ("ACSTFCO", "CUST-FICO-SCORE-X"),
    ("DOBYEAR", "CUST-DOB-YEAR"),
    ("DOBMON", "CUST-DOB-MON"),
    ("DOBDAY", "CUST-DOB-DAY"),
    ("ACSFNAM", "CUST-FIRST-NAME"),
    ("ACSMNAM", "CUST-MIDDLE-NAME"),
    ("ACSLNAM", "CUST-LAST-NAME"),
    ("ACSADL1", "CUST-ADDR-LINE-1"),
    ("ACSADL2", "CUST-ADDR-LINE-2"),
    ("ACSCITY", "CUST-ADDR-LINE-3"),
    ("ACSSTTE", "CUST-ADDR-STATE-CD"),
    ("ACSCTRY", "CUST-ADDR-COUNTRY-CD"),
    ("ACSZIPC", "CUST-ADDR-ZIP"),
    ("ACSPH1A", "CUST-PHONE-NUM-1A"),
    ("ACSPH1B", "CUST-PHONE-NUM-1B"),
    ("ACSPH1C", "CUST-PHONE-NUM-1C"),
    ("ACSPH2A", "CUST-PHONE-NUM-2A"),
    ("ACSPH2B", "CUST-PHONE-NUM-2B"),
    ("ACSPH2C", "CUST-PHONE-NUM-2C"),
    ("ACSGOVT", "CUST-GOVT-ISSUED-ID"),
    ("ACSEFTC", "CUST-EFT-ACCOUNT-ID"),
    ("ACSPFLG", "CUST-PRI-HOLDER-IND"),
)
_MONEY = ("CREDIT-LIMIT", "CASH-CREDIT-LIMIT", "CURR-BAL", "CURR-CYC-CREDIT", "CURR-CYC-DEBIT")
_MONEY_FIELD = {
    "CREDIT-LIMIT": "ACRDLIM",
    "CASH-CREDIT-LIMIT": "ACSHLIM",
    "CURR-BAL": "ACURBAL",
    "CURR-CYC-CREDIT": "ACRCYCR",
    "CURR-CYC-DEBIT": "ACRCYDB",
}
_MONEY_FLAG = {
    "CREDIT-LIMIT": "CRED-LIMIT",
    "CASH-CREDIT-LIMIT": "CASH-CREDIT-LIMIT",
    "CURR-BAL": "CURR-BAL",
    "CURR-CYC-CREDIT": "CURR-CYC-CREDIT",
    "CURR-CYC-DEBIT": "CURR-CYC-DEBIT",
}
# 3202/3203: map field -> ACUP-*-<item> shown as is
_SHOWN = tuple(
    (f, item)
    for f, item in _RECEIVED
    if item not in _MONEY and not item.startswith(("CUST-SSN-", "CUST-PHONE-NUM-"))
)

# WS-NON-KEY-FLAGS / WS-EDIT-US-SSN-FLGS with the map field each one highlights, in
# 3300-SETUP-SCREEN-ATTRS cursor order (ADDRESS-LINE-2 is only ever coloured, never edited)
_FLAG_FIELDS = (
    ("ACCT-STATUS", "ACSTTUS"),
    ("OPEN-YEAR", "OPNYEAR"),
    ("OPEN-MONTH", "OPNMON"),
    ("OPEN-DAY", "OPNDAY"),
    ("CRED-LIMIT", "ACRDLIM"),
    ("EXPIRY-YEAR", "EXPYEAR"),
    ("EXPIRY-MONTH", "EXPMON"),
    ("EXPIRY-DAY", "EXPDAY"),
    ("CASH-CREDIT-LIMIT", "ACSHLIM"),
    ("REISSUE-YEAR", "RISYEAR"),
    ("REISSUE-MONTH", "RISMON"),
    ("REISSUE-DAY", "RISDAY"),
    ("CURR-BAL", "ACURBAL"),
    ("CURR-CYC-CREDIT", "ACRCYCR"),
    ("CURR-CYC-DEBIT", "ACRCYDB"),
    ("EDIT-US-SSN-PART1", "ACTSSN1"),
    ("EDIT-US-SSN-PART2", "ACTSSN2"),
    ("EDIT-US-SSN-PART3", "ACTSSN3"),
    ("DT-OF-BIRTH-YEAR", "DOBYEAR"),
    ("DT-OF-BIRTH-MONTH", "DOBMON"),
    ("DT-OF-BIRTH-DAY", "DOBDAY"),
    ("FICO-SCORE", "ACSTFCO"),
    ("FIRST-NAME", "ACSFNAM"),
    ("MIDDLE-NAME", "ACSMNAM"),
    ("LAST-NAME", "ACSLNAM"),
    ("ADDRESS-LINE-1", "ACSADL1"),
    ("STATE", "ACSSTTE"),
    ("ZIPCODE", "ACSZIPC"),
    ("CITY", "ACSCITY"),
    ("COUNTRY", "ACSCTRY"),
    ("PHONE-NUM-1A", "ACSPH1A"),
    ("PHONE-NUM-1B", "ACSPH1B"),
    ("PHONE-NUM-1C", "ACSPH1C"),
    ("PHONE-NUM-2A", "ACSPH2A"),
    ("PHONE-NUM-2B", "ACSPH2B"),
    ("PHONE-NUM-2C", "ACSPH2C"),
    ("EFT-ACCOUNT-ID", "ACSEFTC"),
    ("PRI-CARDHOLDER", "ACSPFLG"),
    ("ADDRESS-LINE-2", "ACSADL2"),
)
_SSN_FLAGS = ("EDIT-US-SSN-PART1", "EDIT-US-SSN-PART2", "EDIT-US-SSN-PART3")
_PROTECTED = (
    "ACCTSID",
    "ACSTTUS",
    "ACRDLIM",
    "ACSHLIM",
    "ACURBAL",
    "ACRCYCR",
    "ACRCYDB",
    "OPNYEAR",
    "OPNMON",
    "OPNDAY",
    "EXPYEAR",
    "EXPMON",
    "EXPDAY",
    "RISYEAR",
    "RISMON",
    "RISDAY",
    "AADDGRP",
    "ACSTNUM",
    "ACTSSN1",
    "ACTSSN2",
    "ACTSSN3",
    "ACSTFCO",
    "DOBYEAR",
    "DOBMON",
    "DOBDAY",
    "ACSFNAM",
    "ACSMNAM",
    "ACSLNAM",
    "ACSADL1",
    "ACSADL2",
    "ACSCITY",
    "ACSSTTE",
    "ACSZIPC",
    "ACSCTRY",
    "ACSPH1A",
    "ACSPH1B",
    "ACSPH1C",
    "ACSPH2A",
    "ACSPH2B",
    "ACSPH2C",
    "ACSGOVT",
    "ACSEFTC",
    "ACSPFLG",
    "INFOMSG",
)


class COACTUPC(CcardProgram):
    """COACTUPC (CAUP): account + customer update. ACUP-CHANGE-ACTION drives a fetch, edit,
    confirm (PF5), save cycle; methods are named after the COBOL paragraphs."""

    PGM, TRAN, MAPSET, MAP = "COACTUPC", "CAUP", "COACTUP", "CACTUPA"
    THIS_LEN = ACUP.length

    def __init__(self, t: Task):
        super().__init__(t)
        self.flag = {name: " " for name, _ in _FLAG_FIELDS}
        self.acct_flag = self.cust_flag = " "
        self.info_msg = ""
        self.changed = False  # WS-DATACHANGED-FLAG
        self.found_acct = self.found_cust = False
        self.cc_acct_id = " " * 11
        self.money_x = dict.fromkeys(_MONEY, " " * 15)  # ALPHA-VARS-FOR-DATA-EDITING
        self.acct, self.cust, self.xref = ACCOUNT.wrap(), CUSTOMER.wrap(), XREF.wrap()

    @property
    def action(self) -> str:
        return self.st["ACUP-CHANGE-ACTION"]

    @action.setter
    def action(self, value: str) -> None:
        self.st["ACUP-CHANGE-ACTION"] = value

    def msg(self, text: str) -> None:
        """``IF WS-RETURN-MSG-OFF STRING ... INTO WS-RETURN-MSG``, flagging INPUT-ERROR."""
        self.input_error = True
        if not self.return_msg.strip(" "):
            self.return_msg = text[:75]

    def reset_non_key_flags(self) -> None:
        """MOVE LOW-VALUES TO WS-NON-KEY-FLAGS (the SSN flags live elsewhere)."""
        for name in self.flag:
            if name not in _SSN_FLAGS:
                self.flag[name] = LOW

    # ------------------------------------------------------------------ 0000-MAIN
    def main(self) -> None:
        t = self.t
        self.load_commarea()
        ca = self.ca
        self.st = ACUP.wrap(self.this)
        if t.eibcalen == 0:
            self.st["ACUP-CHANGE-ACTION"] = " "
            self.st.raw = " " * ACUP.length
            ca["CDEMO-PGM-CONTEXT"] = 0
            self.action = LOW
        action, ctx = self.action, ca["CDEMO-PGM-CONTEXT"]
        not_fetched = action in (LOW, " ")
        aid = self.aid
        if not (
            aid in ("ENTER", "PF3")
            or (aid == "PF5" and action == "N")
            or (aid == "PF12" and not not_fetched)
        ):
            self.aid = aid = "ENTER"
        if aid == "PF3":
            t.syncpoint()
            self.pf3_exit()
        elif (not_fetched and ctx == "0") or (
            ca["CDEMO-FROM-PROGRAM"] == self.MENU_PGM and ctx != "1"
        ):
            self.st.raw = " " * ACUP.length
            self.send_map()
            ca["CDEMO-PGM-CONTEXT"] = 1
            self.action = LOW
        elif action in ("C", "L", "F"):
            self.st.raw = " " * ACUP.length
            ca["CDEMO-ACCT-ID"] = 0
            ca["CDEMO-PGM-CONTEXT"] = 0
            self.send_map()
            ca["CDEMO-PGM-CONTEXT"] = 1
            self.action = LOW
        else:
            self.receive_map()
            self.edit_map_inputs()
            self.decide_action()
            self.send_map()
        self.this = self.st.raw
        self.common_return()

    # ------------------------------------------------------------------ 1100-RECEIVE-MAP
    def receive_map(self) -> None:
        m, st = self.map, self.st
        self.t.receive(m)
        st["ACUP-NEW-DETAILS"] = " "
        starred = m["ACCTSID"].rstrip(" ") in ("*", "")
        self.cc_acct_id = LOW * 11 if starred else m["ACCTSID"]
        st["ACUP-NEW-ACCT-ID-X"] = LOW if starred else m["ACCTSID"]
        if self.action in (LOW, " "):
            return
        for field_name, item in _RECEIVED:
            value = m[field_name]
            starred = value.rstrip(" ") in ("*", "")
            if item in _MONEY:
                self.money_x[item] = LOW * 15 if starred else value
                if not starred and check_numval(value, currency=True) == 0:
                    st[f"ACUP-NEW-{item}-N"] = fit(numval(value, currency=True), 12, 2)
            else:
                st["ACUP-NEW-" + item] = LOW if starred else value

    # ------------------------------------------------------------------ 1200-EDIT-MAP-INPUTS
    def edit_map_inputs(self) -> None:
        st = self.st
        self.input_error = False
        if self.action in (LOW, " "):
            self.edit_account()
            st["ACUP-OLD-ACCT-DATA"] = LOW
            if self.acct_flag == " ":
                self.return_msg = NO_SEARCH_CRITERIA_RECEIVED
            return
        self.info_msg = FOUND_ACCOUNT_DATA
        self.found_acct = self.found_cust = True
        self.acct_flag = self.cust_flag = "1"
        self.compare_old_new()
        if not self.changed or self.action in ("N", "C"):
            self.reset_non_key_flags()
            return
        self.action = "E"
        f = self.flag
        f["ACCT-STATUS"] = self.edit_yesno("Account Status", st["ACUP-NEW-ACTIVE-STATUS"])
        f["OPEN-YEAR"], f["OPEN-MONTH"], f["OPEN-DAY"], _ = self.edit_date_ccyymmdd(
            "Open Date", st["ACUP-NEW-OPEN-DATE"]
        )
        f["CRED-LIMIT"] = self.edit_signed_9v2("Credit Limit", self.money_x["CREDIT-LIMIT"])
        f["EXPIRY-YEAR"], f["EXPIRY-MONTH"], f["EXPIRY-DAY"], _ = self.edit_date_ccyymmdd(
            "Expiry Date", st["ACUP-NEW-EXPIRAION-DATE"]
        )
        f["CASH-CREDIT-LIMIT"] = self.edit_signed_9v2(
            "Cash Credit Limit", self.money_x["CASH-CREDIT-LIMIT"]
        )
        f["REISSUE-YEAR"], f["REISSUE-MONTH"], f["REISSUE-DAY"], _ = self.edit_date_ccyymmdd(
            "Reissue Date", st["ACUP-NEW-REISSUE-DATE"]
        )
        f["CURR-BAL"] = self.edit_signed_9v2("Current Balance", self.money_x["CURR-BAL"])
        f["CURR-CYC-CREDIT"] = self.edit_signed_9v2(
            "Current Cycle Credit Limit", self.money_x["CURR-CYC-CREDIT"]
        )
        f["CURR-CYC-DEBIT"] = self.edit_signed_9v2(
            "Current Cycle Debit Limit", self.money_x["CURR-CYC-DEBIT"]
        )
        self.edit_us_ssn()
        dob = self.edit_date_ccyymmdd("Date of Birth", st["ACUP-NEW-CUST-DOB-YYYY-MM-DD"])
        f["DT-OF-BIRTH-YEAR"], f["DT-OF-BIRTH-MONTH"], f["DT-OF-BIRTH-DAY"], date8 = dob
        if (f["DT-OF-BIRTH-YEAR"] + f["DT-OF-BIRTH-MONTH"] + f["DT-OF-BIRTH-DAY"]) == LOW * 3:
            (f["DT-OF-BIRTH-YEAR"], f["DT-OF-BIRTH-MONTH"], f["DT-OF-BIRTH-DAY"]) = (
                self.edit_date_of_birth("Date of Birth", date8)
            )
        f["FICO-SCORE"] = self.edit_num_reqd("FICO Score", st["ACUP-NEW-CUST-FICO-SCORE-X"], 3)
        if f["FICO-SCORE"] == LOW and not 300 <= int(st["ACUP-NEW-CUST-FICO-SCORE-X"]) <= 850:
            f["FICO-SCORE"] = "0"  # 1275-EDIT-FICO-SCORE
            self.msg("FICO Score: should be between 300 and 850")
        f["FIRST-NAME"] = self.edit_alpha_reqd("First Name", st["ACUP-NEW-CUST-FIRST-NAME"], 25)
        f["MIDDLE-NAME"] = self.edit_alpha_opt("Middle Name", st["ACUP-NEW-CUST-MIDDLE-NAME"], 25)
        f["LAST-NAME"] = self.edit_alpha_reqd("Last Name", st["ACUP-NEW-CUST-LAST-NAME"], 25)
        f["ADDRESS-LINE-1"] = self.edit_mandatory(
            "Address Line 1", st["ACUP-NEW-CUST-ADDR-LINE-1"], 50
        )
        state = st["ACUP-NEW-CUST-ADDR-STATE-CD"]
        f["STATE"] = self.edit_alpha_reqd("State", state, 2)
        if f["STATE"] == LOW and state not in US_STATE_CODES:
            f["STATE"] = "0"  # 1270-EDIT-US-STATE-CD
            self.msg("State: is not a valid state code")
        f["ZIPCODE"] = self.edit_num_reqd("Zip", st["ACUP-NEW-CUST-ADDR-ZIP"], 5)
        f["CITY"] = self.edit_alpha_reqd("City", st["ACUP-NEW-CUST-ADDR-LINE-3"], 50)
        f["COUNTRY"] = self.edit_alpha_reqd("Country", st["ACUP-NEW-CUST-ADDR-COUNTRY-CD"], 3)
        f["PHONE-NUM-1A"], f["PHONE-NUM-1B"], f["PHONE-NUM-1C"] = self.edit_us_phone_num(
            "Phone Number 1", st["ACUP-NEW-CUST-PHONE-NUM-1"]
        )
        f["PHONE-NUM-2A"], f["PHONE-NUM-2B"], f["PHONE-NUM-2C"] = self.edit_us_phone_num(
            "Phone Number 2", st["ACUP-NEW-CUST-PHONE-NUM-2"]
        )
        f["EFT-ACCOUNT-ID"] = self.edit_num_reqd(
            "EFT Account Id", st["ACUP-NEW-CUST-EFT-ACCOUNT-ID"], 10
        )
        f["PRI-CARDHOLDER"] = self.edit_yesno(
            "Primary Card Holder", st["ACUP-NEW-CUST-PRI-HOLDER-IND"]
        )
        if f["STATE"] == LOW and f["ZIPCODE"] == LOW:
            if state + st["ACUP-NEW-CUST-ADDR-ZIP"][:2] not in US_STATE_ZIP2_COMBOS:
                f["STATE"] = f["ZIPCODE"] = "0"  # 1280-EDIT-US-STATE-ZIP-CD
                self.msg("Invalid zip code for state")
        if not self.input_error:
            self.action = "N"

    def compare_old_new(self) -> None:
        """1205-COMPARE-OLD-NEW: raw compares, or UPPER-CASE(TRIM()) where the COBOL says so."""
        st = self.st

        def norm(item: str) -> tuple[str, ...]:
            return tuple(
                st[f"ACUP-{s}-{item}"].strip(" ").translate(TO_UPPER) for s in ("NEW", "OLD")
            )

        acct_raw = (
            "ACCT-ID-X",
            "CURR-BAL",
            "CREDIT-LIMIT",
            "CASH-CREDIT-LIMIT",
            "OPEN-DATE",
            "EXPIRAION-DATE",
            "REISSUE-DATE",
            "CURR-CYC-CREDIT",
            "CURR-CYC-DEBIT",
        )
        cust_trim = (
            "CUST-ID-X",
            "CUST-FIRST-NAME",
            "CUST-MIDDLE-NAME",
            "CUST-LAST-NAME",
            "CUST-ADDR-LINE-1",
            "CUST-ADDR-LINE-2",
            "CUST-ADDR-LINE-3",
            "CUST-ADDR-STATE-CD",
            "CUST-ADDR-COUNTRY-CD",
            "CUST-ADDR-ZIP",
        )
        cust_raw = (
            "CUST-PHONE-NUM-1A",
            "CUST-PHONE-NUM-1B",
            "CUST-PHONE-NUM-1C",
            "CUST-PHONE-NUM-2A",
            "CUST-PHONE-NUM-2B",
            "CUST-PHONE-NUM-2C",
            "CUST-SSN-X",
        )
        cust_raw2 = ("CUST-DOB-YYYY-MM-DD", "CUST-EFT-ACCOUNT-ID")
        status = st["ACUP-NEW-ACTIVE-STATUS"].translate(TO_UPPER) == st[
            "ACUP-OLD-ACTIVE-STATUS"
        ].translate(TO_UPPER)
        acct_same = (
            status
            and all(st["ACUP-NEW-" + i] == st["ACUP-OLD-" + i] for i in acct_raw)
            and len(set(norm("GROUP-ID"))) == 1
        )
        cust_same = (
            all(len(set(norm(i))) == 1 for i in cust_trim)
            and all(st["ACUP-NEW-" + i] == st["ACUP-OLD-" + i] for i in cust_raw)
            and len(set(norm("CUST-GOVT-ISSUED-ID"))) == 1
            and all(st["ACUP-NEW-" + i] == st["ACUP-OLD-" + i] for i in cust_raw2)
            and len(set(norm("CUST-PRI-HOLDER-IND"))) == 1
            and st["ACUP-NEW-CUST-FICO-SCORE-X"] == st["ACUP-OLD-CUST-FICO-SCORE-X"]
        )
        self.changed = not (acct_same and cust_same)
        if not self.changed:
            self.return_msg = NO_CHANGES_DETECTED

    def edit_account(self) -> None:
        """1210-EDIT-ACCOUNT."""
        ca, st, cc = self.ca, self.st, self.cc_acct_id
        self.acct_flag = "0"
        if is_blank(cc):
            self.input_error = True
            self.acct_flag = " "
            if not self.return_msg.strip(" "):
                self.return_msg = PROMPT_FOR_ACCT
            ca["CDEMO-ACCT-ID"] = 0
            st["ACUP-NEW-ACCT-ID"] = 0
            return
        st.put("ACUP-NEW-ACCT-ID", move_to_numeric(cc, 11))
        if not is_numeric(cc) or numdisp(cc) == 0:
            self.msg("Account Number if supplied must be a 11 digit Non-Zero Number")
            ca["CDEMO-ACCT-ID"] = 0
            return
        ca.put("CDEMO-ACCT-ID", move_to_numeric(cc, 11))
        self.acct_flag = "1"

    def edit_mandatory(self, name: str, value: str, length: int) -> str:
        """1215-EDIT-MANDATORY."""
        s = value.ljust(length)[:length]
        if s == LOW * length or not s.strip(" "):
            self.msg(f"{name[:25].strip()} must be supplied.")
            return "B"
        return LOW

    def edit_yesno(self, name: str, value: str) -> str:
        """1220-EDIT-YESNO: the flag ends up holding Y/N, or B (blank) / 0 (not ok)."""
        if value in (LOW, " ", "0"):
            self.msg(f"{name[:25].strip()} must be supplied.")
            return "B"
        if value in ("Y", "N"):
            return value
        self.msg(f"{name[:25].strip()} must be Y or N.")
        return "0"

    def edit_alpha_reqd(self, name: str, value: str, length: int) -> str:
        """1225-EDIT-ALPHA-REQD: INSPECT CONVERTING letters to spaces, then TRIM."""
        s = value.ljust(length)[:length]
        if s == LOW * length or not s.strip(" "):
            self.msg(f"{name[:25].strip()} must be supplied.")
            return "B"
        if s.translate(ALPHA_TO_SPACE).strip(" "):
            self.msg(f"{name[:25].strip()} can have alphabets only.")
            return "0"
        return LOW

    def edit_alpha_opt(self, name: str, value: str, length: int) -> str:
        """1235-EDIT-ALPHA-OPT: blank is fine."""
        s = value.ljust(length)[:length]
        if s == LOW * length or not s.strip(" "):
            return LOW
        if s.translate(ALPHA_TO_SPACE).strip(" "):
            self.msg(f"{name[:25].strip()} can have alphabets only.")
            return "0"
        return LOW

    def edit_num_reqd(self, name: str, value: str, length: int) -> str:
        """1245-EDIT-NUM-REQD."""
        s = value.ljust(length)[:length]
        if s == LOW * length or not s.strip(" "):
            self.msg(f"{name[:25].strip()} must be supplied.")
            return "B"
        if not is_numeric(s):
            self.msg(f"{name[:25].strip()} must be all numeric.")
            return "0"
        if int(s) == 0:
            self.msg(f"{name[:25].strip()} must not be zero.")
            return "0"
        return LOW

    def edit_signed_9v2(self, name: str, value: str) -> str:
        """1250-EDIT-SIGNED-9V2: FUNCTION TEST-NUMVAL-C."""
        if value in (LOW * 15, " " * 15):
            self.msg(f"{name[:25].strip()} must be supplied.")
            return "B"
        if check_numval(value, currency=True):
            self.msg(f"{name[:25].strip()} is not valid")
            return "0"
        return LOW

    def edit_us_phone_num(self, name: str, phone: str) -> list[str]:
        """1260-EDIT-US-PHONE-NUM: (AAA)BBB-CCCC, each part edited on its own."""
        name = name[:25].strip()
        a, b, c = phone[1:4], phone[5:8], phone[9:13]
        a_blank, b_blank = a in ("   ", LOW * 3), b in ("   ", LOW * 3)
        if a_blank and b_blank and (a == "   " or c == LOW * 4):
            return [LOW] * 3
        flags = ["0", "0", "0"]
        if a_blank:
            flags[0] = "B"
            self.msg(f"{name}: Area code must be supplied.")
        elif not is_numeric(a):
            self.msg(f"{name}: Area code must be A 3 digit number.")
        elif int(a) == 0:
            self.msg(f"{name}: Area code cannot be zero")
        elif a not in GENERAL_PURPOSE_AREA_CODES:
            self.msg(f"{name}: Not valid North America general purpose area code")
        else:
            flags[0] = LOW
        for i, (part, label, digits) in enumerate(
            ((b, "Prefix code", 3), (c, "Line number code", 4)), 1
        ):
            if part in (" " * digits, LOW * digits):
                flags[i] = "B"
                self.msg(f"{name}: {label} must be supplied.")
            elif not is_numeric(part):
                self.msg(f"{name}: {label} must be A {digits} digit number.")
            elif int(part) == 0:
                self.msg(f"{name}: {label} cannot be zero")
            else:
                flags[i] = LOW
        return flags

    def edit_us_ssn(self) -> None:
        """1265-EDIT-US-SSN: parts 2 and 3 are only edited when part 1 passed 1245."""
        st, f = self.st, self.flag
        part1 = st["ACUP-NEW-CUST-SSN-1"]
        f["EDIT-US-SSN-PART1"] = self.edit_num_reqd("SSN: First 3 chars", part1, 3)
        if f["EDIT-US-SSN-PART1"] != LOW:
            return
        if int(part1) in (0, 666) or 900 <= int(part1) <= 999:
            f["EDIT-US-SSN-PART1"] = "0"
            self.msg("SSN: First 3 chars: should not be 000, 666, or between 900 and 999")
        f["EDIT-US-SSN-PART2"] = self.edit_num_reqd(
            "SSN 4th & 5th chars", st["ACUP-NEW-CUST-SSN-2"], 2
        )
        f["EDIT-US-SSN-PART3"] = self.edit_num_reqd(
            "SSN Last 4 chars", st["ACUP-NEW-CUST-SSN-3"], 4
        )

    def edit_date_ccyymmdd(self, name: str, date8: str) -> tuple[str, str, str, str]:
        """CSUTLDPY EDIT-DATE-CCYYMMDD on WS-EDIT-DATE-CCYYMMDD.

        Returns the year/month/day flags and the edited date (month and day re-stored
        through NUMVAL). Flags end LOW-VALUES (valid) once CSUTLDTC has been called, even
        when it rejected the date (EDIT-DATE-LE-EXIT falls into SET WS-EDIT-DATE-IS-VALID)."""
        name = name[:25].strip()
        ccyy, mm, dd = date8[0:4], date8[4:6], date8[6:8]
        f = ["0", "0", "0"]
        if ccyy in (LOW * 4, " " * 4):  # EDIT-YEAR-CCYY
            f[0] = "B"
            self.msg(f"{name} : Year must be supplied.")
        elif not is_numeric(ccyy):
            self.msg(f"{name} must be 4 digit number.")
        elif ccyy[:2] not in ("19", "20"):
            self.msg(f"{name} : Century is not valid.")
        else:
            f[0] = LOW
        if mm in (LOW * 2, "  "):  # EDIT-MONTH
            f[1] = "B"
            self.msg(f"{name} : Month must be supplied.")
        elif not 1 <= numdisp(mm) <= 12 or check_numval(mm):
            self.msg(f"{name}: Month must be a number between 1 and 12.")
        else:
            mm = f"{abs(int(numval(mm))) % 100:02d}"
            f[1] = LOW
        f[2] = LOW  # EDIT-DAY
        if dd in (LOW * 2, "  "):
            f[2] = "B"
            self.msg(f"{name} : Day must be supplied.")
        elif check_numval(dd):
            f[2] = "0"
            self.msg(f"{name}:day must be a number between 1 and 31.")
        else:
            dd = f"{abs(int(numval(dd))) % 100:02d}"
            if not 1 <= numdisp(dd) <= 31:
                f[2] = "0"
                self.msg(f"{name}:day must be a number between 1 and 31.")
        date8 = ccyy + mm + dd
        month, day = numdisp(mm), numdisp(dd)  # EDIT-DAY-MONTH-YEAR
        if month not in (1, 3, 5, 7, 8, 10, 12) and day == 31:
            self.msg(f"{name}:Cannot have 31 days in this month.")
            return f[0], "0", "0", date8
        if month == 2 and day == 30:
            self.msg(f"{name}:Cannot have 30 days in this month.")
            return f[0], "0", "0", date8
        if month == 2 and day == 29:
            divisor = 400 if numdisp(ccyy[2:4]) == 0 else 4
            if abs(display_int(ccyy)) % divisor:
                self.msg(f"{name}:Not a leap year.Cannot have 29 days in this month.")
                return "0", "0", "0", date8
        if f != [LOW] * 3:
            return f[0], f[1], f[2], date8
        sev, msg_no = csutldtc(self.t.ceedays, date8, "YYYYMMDD")  # EDIT-DATE-LE
        if sev != "0000":
            self.msg(f"{name} validation error Sev code: {sev} Message code: {msg_no}")
        return LOW, LOW, LOW, date8

    def edit_date_of_birth(self, name: str, date8: str) -> tuple[str, str, str]:
        """CSUTLDPY EDIT-DATE-OF-BIRTH: INTEGER-OF-DATE(dob) must be before today."""
        try:
            dob = date(int(date8[0:4]), int(date8[4:6]), int(date8[6:8])).toordinal()
        except ValueError:
            dob = 0
        if self.t.now.date().toordinal() > dob:
            return LOW, LOW, LOW
        self.msg(f"{name}:cannot be in the future ")
        return "0", "0", "0"

    # ------------------------------------------------------------------ 2000-DECIDE-ACTION
    def decide_action(self) -> None:
        action, ca = self.action, self.ca
        if action in (LOW, " ") or self.aid == "PF12":
            if self.acct_flag == "1":
                self.return_msg = ""
                self.read_acct()
                if self.found_cust:
                    self.action = "S"
        elif action == "S":
            if not (self.input_error or self.return_msg == NO_CHANGES_DETECTED):
                self.action = "N"
        elif action == "E":
            pass
        elif action == "N" and self.aid == "PF5":
            self.write_processing()
            self.action = {
                COULD_NOT_LOCK_ACCT: "L",
                LOCKED_BUT_UPDATE_FAILED: "F",
                DATA_WAS_CHANGED: "S",
            }.get(self.return_msg, "C")
        elif action == "N":
            pass
        elif action == "C":
            self.action = "S"
            if is_blank(ca["CDEMO-FROM-TRANID"]):
                ca["CDEMO-ACCT-ID"] = 0
                ca["CDEMO-CARD-NUM"] = 0
                ca["CDEMO-ACCT-STATUS"] = LOW
        else:
            self.t.abend("0001")

    # ------------------------------------------------------------------ 3000-SEND-MAP
    def send_map(self) -> None:
        m = self.map
        m.low()
        self.t.header(m, self.TRAN, self.PGM)
        self.setup_screen_vars()
        self.setup_infomsg()
        self.setup_screen_attrs()
        self.setup_infomsg_attrs()
        self.t.send_map(m, ("CURSOR", "ERASE", "FREEKB"))

    def setup_screen_vars(self) -> None:
        """3200-SETUP-SCREEN-VARS."""
        m, action = self.map, self.action
        if self.ca["CDEMO-PGM-CONTEXT"] == "0":
            return
        acct_zero = numdisp(self.cc_acct_id) == 0
        m["ACCTSID"] = LOW if acct_zero and self.acct_flag == "1" else self.cc_acct_id
        if action in (LOW, " ") or acct_zero:
            return  # 3201-SHOW-INITIAL-VALUES: the fields are already LOW-VALUES
        if action in ("E", "N", "C", "L", "F"):
            self.show_values("NEW")
        else:
            self.show_values("OLD")

    def show_values(self, side: str) -> None:
        """3202-SHOW-ORIGINAL-VALUES (OLD) / 3203-SHOW-UPDATED-VALUES (NEW)."""
        m, st = self.map, self.st
        p = f"ACUP-{side}-"
        if side == "OLD":
            self.reset_non_key_flags()
            self.info_msg = PROMPT_FOR_CHANGES
            if not (self.found_acct or self.found_cust):
                return
        for item, field_name in _MONEY_FIELD.items():
            if side == "OLD" or self.flag[_MONEY_FLAG[item]] == LOW:
                m[field_name] = edit(st.num(f"{p}{item}-N"), MONEY_PIC)
            else:
                m[field_name] = self.money_x[item]
        for field_name, item in _SHOWN:
            is_cust = item.startswith("CUST-")
            if side == "OLD" and is_cust and not self.found_cust:
                continue
            m[field_name] = st[p + item]
        if side == "OLD" and not self.found_cust:
            return
        if side == "OLD":
            ssn, ph1, ph2 = (
                st[p + "CUST-SSN-X"],
                st[p + "CUST-PHONE-NUM-1"],
                st[p + "CUST-PHONE-NUM-2"],
            )
            parts: tuple[str, ...] = (
                ssn[0:3],
                ssn[3:5],
                ssn[5:9],
                ph1[1:4],
                ph1[5:8],
                ph1[9:13],
                ph2[1:4],
                ph2[5:8],
                ph2[9:13],
            )
        else:
            parts = tuple(
                st[p + i]
                for i in (
                    "CUST-SSN-1",
                    "CUST-SSN-2",
                    "CUST-SSN-3",
                    "CUST-PHONE-NUM-1A",
                    "CUST-PHONE-NUM-1B",
                    "CUST-PHONE-NUM-1C",
                    "CUST-PHONE-NUM-2A",
                    "CUST-PHONE-NUM-2B",
                    "CUST-PHONE-NUM-2C",
                )
            )
        for field_name, value in zip(
            (
                "ACTSSN1",
                "ACTSSN2",
                "ACTSSN3",
                "ACSPH1A",
                "ACSPH1B",
                "ACSPH1C",
                "ACSPH2A",
                "ACSPH2B",
                "ACSPH2C",
            ),
            parts,
            strict=True,
        ):
            m[field_name] = value

    def setup_infomsg(self) -> None:
        """3250-SETUP-INFOMSG."""
        action = self.action
        if self.ca["CDEMO-PGM-CONTEXT"] == "0" or action in (LOW, " "):
            self.info_msg = PROMPT_FOR_SEARCH_KEYS
        elif action in ("S", "E"):
            self.info_msg = PROMPT_FOR_CHANGES
        elif action == "N":
            self.info_msg = PROMPT_FOR_CONFIRMATION
        elif action == "C":
            self.info_msg = CONFIRM_UPDATE_SUCCESS
        elif action in ("L", "F"):
            self.info_msg = INFORM_FAILURE
        elif is_blank(self.info_msg.ljust(40)):
            self.info_msg = PROMPT_FOR_SEARCH_KEYS
        self.map["INFOMSG"] = self.info_msg[:40]
        self.map["ERRMSG"] = self.return_msg

    def setup_screen_attrs(self) -> None:
        """3300-SETUP-SCREEN-ATTRS (3310/3320 protect/unprotect, cursor, CSSETATY colours)."""
        m, action, ca, f = self.map, self.action, self.ca, self.flag
        for field_name in _PROTECTED:
            m.attr[field_name] = DFHBMPRF
        if action in ("S", "E"):
            for field_name in _PROTECTED[1:-1]:
                m.attr[field_name] = DFHBMFSE
            m.attr["ACSTNUM"] = m.attr["ACSCTRY"] = DFHBMPRF
        elif action not in ("N", "C"):
            m.attr["ACCTSID"] = DFHBMFSE
        if self.info_msg == FOUND_ACCOUNT_DATA or self.return_msg == NO_CHANGES_DETECTED:
            cursor = "ACSTTUS"
        elif self.acct_flag in ("0", " "):
            cursor = "ACCTSID"
        else:
            cursor = next(
                (
                    fld
                    for name, fld in _FLAG_FIELDS
                    if f[name] == "0" or (f[name] == "B" and name != "MIDDLE-NAME")
                ),
                "ACCTSID",
            )
        m.cursor[cursor] = -1
        reenter = ca["CDEMO-PGM-CONTEXT"] == "1"
        if ca["CDEMO-LAST-MAPSET"].rstrip() == "COCRDLI":
            m.color["ACCTSID"] = DFHDFCOL
        if self.acct_flag == "0":
            m.color["ACCTSID"] = DFHRED
        if self.acct_flag == " " and reenter:
            m["ACCTSID"] = "*"
            m.color["ACCTSID"] = DFHRED
        if action in (LOW, " ") or self.acct_flag in (" ", "0"):
            return
        for name, field_name in _FLAG_FIELDS:
            if f[name] in ("0", "B") and reenter:
                m.color[field_name] = DFHRED
                if f[name] == "B":
                    m[field_name] = "*"

    def setup_infomsg_attrs(self) -> None:
        """3390-SETUP-INFOMSG-ATTRS."""
        m, action = self.map, self.action
        m.attr["INFOMSG"] = DFHBMDAR if is_blank(self.info_msg.ljust(40)) else DFHBMASB
        if action in ("E", "N", "L", "F"):
            m.attr["FKEY12"] = DFHBMASB
        if self.info_msg == PROMPT_FOR_CONFIRMATION:
            m.attr["FKEY05"] = m.attr["FKEY12"] = DFHBMASB

    # ------------------------------------------------------------------ 9000-READ-ACCT
    def read_acct(self) -> None:
        st = self.st
        st["ACUP-OLD-DETAILS"] = " "
        self.info_msg = ""
        rid_acct = move_to_numeric(self.cc_acct_id, 11)
        st.put("ACUP-OLD-ACCT-ID", rid_acct)
        self.getcardxref_byacct(rid_acct)
        if self.acct_flag == "0":
            return
        self.getacctdata_byacct(rid_acct)
        # DID-NOT-FIND-ACCT-IN-ACCTDAT / -CUST-IN-CUSTDAT never hold: 9300/9400 STRING their
        # own text into WS-RETURN-MSG, so the reads always run on (ruling D-ACU-03)
        self.getcustdata_bycust(self.ca["CDEMO-CUST-ID"])
        self.store_fetched_data()

    def getcardxref_byacct(self, rid_acct: str) -> None:
        """9200-GETCARDXREF-BYACCT."""
        resp, raw = self.t.files.read("CXACAIX", rid_acct)
        if resp == NORMAL:
            self.xref = XREF.wrap(raw)
            self.ca.put("CDEMO-CUST-ID", self.xref["XREF-CUST-ID"])
            self.ca.put("CDEMO-CARD-NUM", move_to_numeric(self.xref["XREF-CARD-NUM"], 16))
            return
        self.input_error = True
        self.acct_flag = "0"
        if resp == NOTFND:
            if not self.return_msg.strip(" "):
                self.return_msg = (
                    f"Account:{rid_acct} not found in Cross ref file.  Resp:"
                    f"{resp_x(resp)} Reas:{resp_x(0)}"
                )[:75]
        else:
            self.return_msg = file_error_message("READ", "CXACAIX", resp)

    def getacctdata_byacct(self, rid_acct: str) -> None:
        """9300-GETACCTDATA-BYACCT."""
        resp, raw = self.t.files.read("ACCTDAT", rid_acct)
        if resp == NORMAL:
            self.acct = ACCOUNT.wrap(raw)
            self.found_acct = True
            return
        self.input_error = True
        self.acct_flag = "0"
        if resp == NOTFND:
            if not self.return_msg.strip(" "):
                self.return_msg = (
                    f"Account:{rid_acct} not found in Acct Master file.Resp:"
                    f"{resp_x(resp)} Reas:{resp_x(0)}"
                )[:75]
        else:
            self.return_msg = file_error_message("READ", "ACCTDAT", resp)

    def getcustdata_bycust(self, rid_cust: str) -> None:
        """9400-GETCUSTDATA-BYCUST."""
        resp, raw = self.t.files.read("CUSTDAT", rid_cust)
        if resp == NORMAL:
            self.cust = CUSTOMER.wrap(raw)
            self.found_cust = True
            return
        self.input_error = True
        self.cust_flag = "0"
        if resp == NOTFND:
            if not self.return_msg.strip(" "):
                self.return_msg = (
                    f"CustId:{rid_cust} not found in customer master.Resp: "
                    f"{resp_x(resp)} REAS:{resp_x(0)}"
                )[:75]
        else:
            self.return_msg = file_error_message("READ", "CUSTDAT", resp)

    def store_fetched_data(self) -> None:
        """9500-STORE-FETCHED-DATA."""
        ca, st, a, c = self.ca, self.st, self.acct, self.cust
        ca.put("CDEMO-ACCT-ID", a["ACCT-ID"])
        ca.put("CDEMO-CUST-ID", c["CUST-ID"])
        ca["CDEMO-CUST-FNAME"] = c["CUST-FIRST-NAME"]
        ca["CDEMO-CUST-MNAME"] = c["CUST-MIDDLE-NAME"]
        ca["CDEMO-CUST-LNAME"] = c["CUST-LAST-NAME"]
        ca["CDEMO-ACCT-STATUS"] = a["ACCT-ACTIVE-STATUS"]
        ca.put("CDEMO-CARD-NUM", move_to_numeric(self.xref["XREF-CARD-NUM"], 16))
        st["ACUP-OLD-DETAILS"] = " "
        st.put("ACUP-OLD-ACCT-ID", a["ACCT-ID"])
        st["ACUP-OLD-ACTIVE-STATUS"] = a["ACCT-ACTIVE-STATUS"]
        for item in _MONEY:
            st[f"ACUP-OLD-{item}-N"] = a.num(f"ACCT-{item}")
        for src, part in (
            ("ACCT-OPEN-DATE", "OPEN"),
            ("ACCT-EXPIRAION-DATE", "EXP"),
            ("ACCT-REISSUE-DATE", "REISSUE"),
            ("CUST-DOB-YYYY-MM-DD", "CUST-DOB"),
        ):
            d = (a if src.startswith("ACCT") else c)[src]
            st[f"ACUP-OLD-{part}-YEAR"] = d[0:4]
            st[f"ACUP-OLD-{part}-MON"] = d[5:7]
            st[f"ACUP-OLD-{part}-DAY"] = d[8:10]
        st["ACUP-OLD-GROUP-ID"] = a["ACCT-GROUP-ID"]
        st.put("ACUP-OLD-CUST-ID", c["CUST-ID"])
        st.put("ACUP-OLD-CUST-SSN", c["CUST-SSN"])
        st.put("ACUP-OLD-CUST-FICO-SCORE", c["CUST-FICO-CREDIT-SCORE"])
        for item in (
            "FIRST-NAME",
            "MIDDLE-NAME",
            "LAST-NAME",
            "ADDR-LINE-1",
            "ADDR-LINE-2",
            "ADDR-LINE-3",
            "ADDR-STATE-CD",
            "ADDR-COUNTRY-CD",
            "ADDR-ZIP",
            "PHONE-NUM-1",
            "PHONE-NUM-2",
            "GOVT-ISSUED-ID",
            "EFT-ACCOUNT-ID",
        ):
            st["ACUP-OLD-CUST-" + item] = c["CUST-" + item]
        st["ACUP-OLD-CUST-PRI-HOLDER-IND"] = c["CUST-PRI-CARD-HOLDER-IND"]

    # ------------------------------------------------------------------ 9600-WRITE-PROCESSING
    def write_processing(self) -> None:
        t, st = self.t, self.st
        resp, raw = t.files.read("ACCTDAT", move_to_numeric(self.cc_acct_id, 11), update=True)
        if resp != NORMAL:
            self.input_error = True
            if not self.return_msg.strip(" "):
                self.return_msg = COULD_NOT_LOCK_ACCT
            return
        self.acct = ACCOUNT.wrap(raw)
        resp, raw = t.files.read("CUSTDAT", self.ca["CDEMO-CUST-ID"], update=True)
        if resp != NORMAL:
            self.input_error = True
            if not self.return_msg.strip(" "):
                self.return_msg = COULD_NOT_LOCK_CUST
            return
        self.cust = CUSTOMER.wrap(raw)
        if self.check_change_in_rec():
            self.return_msg = DATA_WAS_CHANGED
            return
        # ACCT-UPDATE-RECORD has no ACCT-ADDR-ZIP, so the group id lands in the zip
        # columns and the group id columns are blanked (ruling D-ACU-01: preserved)
        upd = ACCT_UPDATE.wrap()
        upd.put("ACCT-UPDATE-ID", st["ACUP-NEW-ACCT-ID"])
        upd["ACCT-UPDATE-ACTIVE-STATUS"] = st["ACUP-NEW-ACTIVE-STATUS"]
        for item in _MONEY:
            upd.put(f"ACCT-UPDATE-{item}", st[f"ACUP-NEW-{item}-N"])
        for dst, part in (
            ("OPEN-DATE", "OPEN"),
            ("EXPIRAION-DATE", "EXP"),
            ("REISSUE-DATE", "REISSUE"),
        ):
            upd["ACCT-UPDATE-" + dst] = "-".join(
                st[f"ACUP-NEW-{part}-{x}"] for x in ("YEAR", "MON", "DAY")
            )
        upd["ACCT-UPDATE-GROUP-ID"] = st["ACUP-NEW-GROUP-ID"]
        cust = CUSTOMER.wrap()
        cust.initialize()
        cust.put("CUST-ID", st["ACUP-NEW-CUST-ID"])
        for item in (
            "FIRST-NAME",
            "MIDDLE-NAME",
            "LAST-NAME",
            "ADDR-LINE-1",
            "ADDR-LINE-2",
            "ADDR-LINE-3",
            "ADDR-STATE-CD",
            "ADDR-COUNTRY-CD",
            "ADDR-ZIP",
            "GOVT-ISSUED-ID",
            "EFT-ACCOUNT-ID",
        ):
            cust["CUST-" + item] = st["ACUP-NEW-CUST-" + item]
        for i in (1, 2):
            p = f"ACUP-NEW-CUST-PHONE-NUM-{i}"
            cust[f"CUST-PHONE-NUM-{i}"] = f"({st[p + 'A']}){st[p + 'B']}-{st[p + 'C']}"
        cust.put("CUST-SSN", st["ACUP-NEW-CUST-SSN"])
        cust["CUST-DOB-YYYY-MM-DD"] = "-".join(
            st[f"ACUP-NEW-CUST-DOB-{x}"] for x in ("YEAR", "MON", "DAY")
        )
        cust["CUST-PRI-CARD-HOLDER-IND"] = st["ACUP-NEW-CUST-PRI-HOLDER-IND"]
        cust.put("CUST-FICO-CREDIT-SCORE", st["ACUP-NEW-CUST-FICO-SCORE"])
        if t.files.rewrite("ACCTDAT", upd.raw) != NORMAL:
            self.return_msg = LOCKED_BUT_UPDATE_FAILED
            return
        if t.files.rewrite("CUSTDAT", cust.raw) != NORMAL:
            self.return_msg = LOCKED_BUT_UPDATE_FAILED
            t.syncpoint(rollback=True)

    def check_change_in_rec(self) -> bool:
        """9700-CHECK-CHANGE-IN-REC: True when the record no longer matches what was shown.

        Its GO TO 9600-WRITE-PROCESSING-EXIT leaves the PERFORMed range; Enterprise COBOL
        returns to 2000-DECIDE-ACTION and that is what is ported (ruling D-ACU-02)."""
        st, a, c = self.st, self.acct, self.cust
        acct_same = (
            a["ACCT-ACTIVE-STATUS"] == st["ACUP-OLD-ACTIVE-STATUS"]
            and all(a.num(f"ACCT-{i}") == st.num(f"ACUP-OLD-{i}-N") for i in _MONEY)
            and all(
                a[src][0:4] + a[src][5:7] + a[src][8:10] == st[f"ACUP-OLD-{dst}"]
                for src, dst in (
                    ("ACCT-OPEN-DATE", "OPEN-DATE"),
                    ("ACCT-EXPIRAION-DATE", "EXPIRAION-DATE"),
                    ("ACCT-REISSUE-DATE", "REISSUE-DATE"),
                )
            )
            and (
                a["ACCT-GROUP-ID"].translate(TO_LOWER)
                == st["ACUP-OLD-GROUP-ID"].translate(TO_LOWER)
            )
        )
        if not acct_same:
            return True
        upper = (
            "FIRST-NAME",
            "MIDDLE-NAME",
            "LAST-NAME",
            "ADDR-LINE-1",
            "ADDR-LINE-2",
            "ADDR-LINE-3",
            "ADDR-STATE-CD",
            "ADDR-COUNTRY-CD",
            "GOVT-ISSUED-ID",
        )
        raw = ("ADDR-ZIP", "PHONE-NUM-1", "PHONE-NUM-2", "EFT-ACCOUNT-ID")
        dob = c["CUST-DOB-YYYY-MM-DD"]
        cust_same = (
            all(
                c["CUST-" + i].translate(TO_UPPER) == st["ACUP-OLD-CUST-" + i].translate(TO_UPPER)
                for i in upper
            )
            and all(c["CUST-" + i] == st["ACUP-OLD-CUST-" + i] for i in raw)
            and c.num("CUST-SSN") == st.num("ACUP-OLD-CUST-SSN")
            and dob[0:4] + dob[5:7] + dob[8:10] == st["ACUP-OLD-CUST-DOB-YYYY-MM-DD"]
            and c["CUST-PRI-CARD-HOLDER-IND"] == st["ACUP-OLD-CUST-PRI-HOLDER-IND"]
            and c.num("CUST-FICO-CREDIT-SCORE") == st.num("ACUP-OLD-CUST-FICO-SCORE")
        )
        return not cust_same


def run_coactupc(t: Task) -> None:
    COACTUPC(t).main()
