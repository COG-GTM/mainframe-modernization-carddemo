"""COACTVWC (CAVW): account view."""
from __future__ import annotations

from ..cics import DFHBMFSE, DFHDFCOL, DFHNEUTR, DFHRED, LOW, Task
from ..cobol import edit, is_numeric
from ..copybooks import ACCOUNT, CUSTOMER, XREF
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
            self._not_found(f"Account:{self.rid_acct} not found in Cross ref file.  Resp:"
                            f"{resp_x(resp)} Reas:{resp_x(0)}")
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
            self._not_found(f"Account:{self.rid_acct} not found in Acct Master file.Resp:"
                            f"{resp_x(resp)} Reas:{resp_x(0)}")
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
            self._not_found(f"CustId:{self.rid_cust} not found in customer master.Resp: "
                            f"{resp_x(resp)} REAS:{resp_x(0)}")
        else:
            self.input_error = True
            self.return_msg = file_error_message("READ", "CUSTDAT", resp)


def run_coactvwc(t: Task) -> None:
    COACTVWC(t).main()
