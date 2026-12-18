"""COCRDLIC (CCLI): credit card list, seven rows per page, optional account/card filters."""

from __future__ import annotations

from decimal import Decimal

from ..cics import (
    DFHBMBRY,
    DFHBMDAR,
    DFHBMFSE,
    DFHBMPRF,
    DFHBMPRO,
    DFHDFCOL,
    DFHNEUTR,
    DFHRED,
    LOW,
    Task,
)
from ..cobol import Layout, N, X, fit, is_blank, is_numeric
from ..copybooks import CARD, COMMAREA
from .ccard import CcardProgram, file_error_message

ROWS = 7
INFORM_REC_ACTIONS = "TYPE S FOR DETAIL, U TO UPDATE ANY RECORD"
NO_RECORDS_FOUND = "NO RECORDS FOUND FOR THIS SEARCH CONDITION."
MORE_THAN_1_ACTION = "PLEASE SELECT ONLY ONE RECORD TO VIEW OR UPDATE"

# WS-THIS-PROGCOMMAREA: the 05 WS-SCREEN-DATA after the 10-levels is still a child of the 01
THIS = Layout(
    "WS-THIS-PROGCOMMAREA (COCRDLIC)",
    X("WS-CA-LAST-CARD-NUM", 16),
    N("WS-CA-LAST-CARD-ACCT-ID", 11),
    X("WS-CA-FIRST-CARD-NUM", 16),
    N("WS-CA-FIRST-CARD-ACCT-ID", 11),
    N("WS-CA-SCREEN-NUM", 1),
    N("WS-CA-LAST-PAGE-DISPLAYED", 1),
    X("WS-CA-NEXT-PAGE-IND", 1),
    X("WS-RETURN-FLAG", 1),
    X("WS-ALL-ROWS", 196),
)


class COCRDLIC(CcardProgram):
    PGM, TRAN, MAPSET, MAP = "COCRDLIC", "CCLI", "COCRDLI", "CCRDLIA"
    THIS_LEN = THIS.length

    def __init__(self, t: Task):
        super().__init__(t)
        self.input_flag = " "
        self.acct_flag = self.card_flag = " "
        self.select = [" "] * ROWS
        self.select_err = [" "] * ROWS
        self.i_selected = 0
        self.protect_rows = " "
        self.error_msg = ""
        self.info_msg = ""
        self.cc_acct_id, self.cc_card_num = " " * 11, " " * 16
        self.rid_cardnum = " " * 16
        self.card = CARD.wrap()

    # -- WS-THIS-PROGCOMMAREA helpers
    def _row(self, i: int) -> str:
        return self.st["WS-ALL-ROWS"][(i - 1) * 28 : i * 28]

    def _set_row(self, i: int, card) -> None:
        rows = self.st["WS-ALL-ROWS"]
        row = card["CARD-ACCT-ID"] + card["CARD-NUM"] + card["CARD-ACTIVE-STATUS"]
        self.st["WS-ALL-ROWS"] = rows[: (i - 1) * 28] + row + rows[i * 28 :]

    def _first_page(self) -> bool:
        return self.st["WS-CA-SCREEN-NUM"] == "1"

    def _reset(self) -> None:
        ca = self.ca
        ca["CDEMO-FROM-TRANID"] = self.TRAN
        ca["CDEMO-FROM-PROGRAM"] = self.PGM
        ca["CDEMO-USER-TYPE"] = "U"
        ca["CDEMO-PGM-CONTEXT"] = 0
        ca["CDEMO-LAST-MAP"] = self.MAP
        ca["CDEMO-LAST-MAPSET"] = self.MAPSET
        self.st["WS-CA-SCREEN-NUM"] = 1
        self.st["WS-CA-LAST-PAGE-DISPLAYED"] = 9

    def main(self) -> None:
        t = self.t
        self.ca, self.st = COMMAREA.wrap(), THIS.wrap()
        if t.eibcalen == 0:
            self._reset()
        else:
            self.ca = t.dfhcommarea(COMMAREA)
            n = COMMAREA.length
            self.st.raw = t.commarea_in[n : n + THIS.length].ljust(THIS.length, LOW)
        ca = self.ca
        if ca["CDEMO-PGM-CONTEXT"] == "0" and ca["CDEMO-FROM-PROGRAM"] != self.PGM:
            self.st = THIS.wrap()
            ca["CDEMO-PGM-CONTEXT"] = 0
            ca["CDEMO-LAST-MAP"] = self.MAP
            self.st["WS-CA-SCREEN-NUM"] = 1
            self.st["WS-CA-LAST-PAGE-DISPLAYED"] = 9
        if t.eibcalen > 0 and ca["CDEMO-FROM-PROGRAM"] == self.PGM:
            self.receive_map()
        if self.aid not in ("ENTER", "PF3", "PF7", "PF8"):
            self.aid = "ENTER"
        aid = self.aid
        if aid == "PF3" and ca["CDEMO-FROM-PROGRAM"] == self.PGM:
            ca["CDEMO-FROM-TRANID"] = self.TRAN
            ca["CDEMO-FROM-PROGRAM"] = self.PGM
            ca["CDEMO-USER-TYPE"] = "U"
            ca["CDEMO-PGM-CONTEXT"] = 0
            ca["CDEMO-LAST-MAPSET"] = self.MAPSET
            ca["CDEMO-LAST-MAP"] = self.MAP
            ca["CDEMO-TO-PROGRAM"] = self.MENU_PGM
            t.xctl(self.MENU_PGM, ca.raw)
        if aid != "PF8":
            self.st["WS-CA-LAST-PAGE-DISPLAYED"] = 9
        sel = self.select[self.i_selected - 1] if 1 <= self.i_selected <= ROWS else ""
        if self.input_flag == "1":
            ca["CDEMO-FROM-PROGRAM"] = self.PGM
            ca["CDEMO-LAST-MAPSET"] = self.MAPSET
            ca["CDEMO-LAST-MAP"] = self.MAP
            if self.acct_flag != "0" and self.card_flag != "0":
                self.read_forward()
            self.send_map()
        elif aid == "PF7" and self._first_page():
            self.rid_cardnum = self.st["WS-CA-FIRST-CARD-NUM"]
            self.read_forward()
            self.send_map()
        elif aid == "PF3" or (
            ca["CDEMO-PGM-CONTEXT"] == "1" and ca["CDEMO-FROM-PROGRAM"] != self.PGM
        ):
            self.ca, self.st = COMMAREA.wrap(), THIS.wrap()
            self._reset()
            self.rid_cardnum = self.st["WS-CA-FIRST-CARD-NUM"]
            self.read_forward()
            self.send_map()
        elif aid == "PF8" and self.st["WS-CA-NEXT-PAGE-IND"] == "Y":
            self.rid_cardnum = self.st["WS-CA-LAST-CARD-NUM"]
            self.st["WS-CA-SCREEN-NUM"] = fit(
                Decimal(ord(self.st["WS-CA-SCREEN-NUM"]) & 0x0F) + 1, 1, 0, False
            )
            self.read_forward()
            self.send_map()
        elif aid == "PF7":
            self.rid_cardnum = self.st["WS-CA-FIRST-CARD-NUM"]
            self.st["WS-CA-SCREEN-NUM"] = fit(
                Decimal(ord(self.st["WS-CA-SCREEN-NUM"]) & 0x0F) - 1, 1, 0, False
            )
            self.read_backwards()
            self.send_map()
        elif aid == "ENTER" and sel in ("S", "U") and ca["CDEMO-FROM-PROGRAM"] == self.PGM:
            ca["CDEMO-FROM-TRANID"] = self.TRAN
            ca["CDEMO-FROM-PROGRAM"] = self.PGM
            ca["CDEMO-USER-TYPE"] = "U"
            ca["CDEMO-PGM-CONTEXT"] = 0
            ca["CDEMO-LAST-MAPSET"] = self.MAPSET
            ca["CDEMO-LAST-MAP"] = self.MAP
            row = self._row(self.i_selected)
            ca.put("CDEMO-ACCT-ID", row[0:11])
            ca.put("CDEMO-CARD-NUM", row[11:27])
            t.xctl("COCRDSLC" if sel == "S" else "COCRDUPC", ca.raw)
        else:
            self.rid_cardnum = self.st["WS-CA-FIRST-CARD-NUM"]
            self.read_forward()
            self.send_map()
        self.common_return()

    def common_return(self) -> None:
        ca = self.ca
        ca["CDEMO-FROM-TRANID"] = self.TRAN
        ca["CDEMO-FROM-PROGRAM"] = self.PGM
        ca["CDEMO-LAST-MAPSET"] = self.MAPSET
        ca["CDEMO-LAST-MAP"] = self.MAP
        self.t.return_(self.TRAN, (ca.raw + self.st.raw).ljust(2000))

    # 1000-SEND-MAP
    def send_map(self) -> None:
        m, st = self.map, self.st
        m.low()
        self.t.header(m, self.TRAN, self.PGM)
        m["PAGENO"] = st["WS-CA-SCREEN-NUM"]
        self.info_msg = ""
        m["INFOMSG"] = ""
        m.color["INFOMSG"] = DFHBMDAR
        for i in range(1, ROWS + 1):  # 1200-SCREEN-ARRAY-INIT
            row = self._row(i)
            if row != LOW * 28:
                m[f"CRDSEL{i}"] = self.select[i - 1]
                m[f"ACCTNO{i}"] = row[0:11]
                m[f"CRDNUM{i}"] = row[11:27]
                m[f"CRDSTS{i}"] = row[27]
        for i in range(1, ROWS + 1):  # 1250-SETUP-ARRAY-ATTRIBS
            f = f"CRDSEL{i}"
            if self._row(i) == LOW * 28 or self.protect_rows == "1":
                m.attr[f] = DFHBMPRF if i == 1 else DFHBMPRO
            else:
                if self.select_err[i - 1] == "1":
                    m.color[f] = DFHRED
                    if i == 1:
                        if self.select[0] in (" ", LOW):
                            m[f] = "*"
                    else:
                        m.cursor[f] = -1
                m.attr[f] = DFHBMFSE
        self.setup_screen_attrs()
        self.setup_message()
        self.t.send_map(m, ("CURSOR", "ERASE", "FREEKB"))

    def setup_screen_attrs(self) -> None:
        m, ca = self.map, self.ca
        if not (
            self.t.eibcalen == 0
            or (ca["CDEMO-PGM-CONTEXT"] == "0" and ca["CDEMO-FROM-PROGRAM"] == self.MENU_PGM)
        ):
            if self.acct_flag in ("1", "0"):
                m["ACCTSID"] = self.cc_acct_id
                m.attr["ACCTSID"] = DFHBMFSE
            elif ca.num("CDEMO-ACCT-ID") == 0:
                m["ACCTSID"] = LOW
            else:
                m["ACCTSID"] = ca["CDEMO-ACCT-ID"]
                m.attr["ACCTSID"] = DFHBMFSE
            if self.card_flag in ("1", "0"):
                m["CARDSID"] = self.cc_card_num
                m.attr["CARDSID"] = DFHBMFSE
            elif ca.num("CDEMO-CARD-NUM") == 0:
                m["CARDSID"] = LOW
            else:
                m["CARDSID"] = ca["CDEMO-CARD-NUM"]
                m.attr["CARDSID"] = DFHBMFSE
        if self.acct_flag == "0":
            m.color["ACCTSID"] = DFHRED
            m.cursor["ACCTSID"] = -1
        if self.card_flag == "0":
            m.color["CARDSID"] = DFHRED
            m.cursor["CARDSID"] = -1
        if self.input_flag != "1":
            m.cursor["ACCTSID"] = -1

    def setup_message(self) -> None:
        m, st, aid = self.map, self.st, self.aid
        no_next = st["WS-CA-NEXT-PAGE-IND"] == LOW
        if self.acct_flag == "0" or self.card_flag == "0":
            pass
        elif aid == "PF7" and self._first_page():
            self.error_msg = "NO PREVIOUS PAGES TO DISPLAY"
        elif aid == "PF8" and no_next and st["WS-CA-LAST-PAGE-DISPLAYED"] == "0":
            self.error_msg = "NO MORE PAGES TO DISPLAY"
        elif aid == "PF8" and no_next:
            self.info_msg = INFORM_REC_ACTIONS
            if st["WS-CA-LAST-PAGE-DISPLAYED"] == "9":
                st["WS-CA-LAST-PAGE-DISPLAYED"] = 0
        else:
            self.info_msg = INFORM_REC_ACTIONS
        m["ERRMSG"] = self.error_msg
        if self.info_msg.strip(" " + LOW) and self.error_msg != NO_RECORDS_FOUND:
            m["INFOMSG"] = self.info_msg
            m.color["INFOMSG"] = DFHNEUTR

    # 2000-RECEIVE-MAP
    def receive_map(self) -> None:
        m = self.map
        self.t.receive(m)
        self.cc_acct_id = m["ACCTSID"]
        self.cc_card_num = m["CARDSID"]
        self.select = [m[f"CRDSEL{i}"] for i in range(1, ROWS + 1)]
        self.input_flag = "0"
        self.protect_rows = "0"
        self.edit_account()
        self.edit_card()
        self.edit_array()

    def edit_account(self) -> None:
        self.acct_flag = " "
        cc = self.cc_acct_id
        if cc in (LOW * 11, " " * 11) or cc == "0" * len(cc):
            self.ca["CDEMO-ACCT-ID"] = 0
            return
        if not is_numeric(cc):
            self.input_flag = "1"
            self.acct_flag = "0"
            self.protect_rows = "1"
            self.error_msg = "ACCOUNT FILTER,IF SUPPLIED MUST BE A 11 DIGIT NUMBER"
            self.ca["CDEMO-ACCT-ID"] = 0
            return
        self.ca.put("CDEMO-ACCT-ID", cc)
        self.acct_flag = "1"

    def edit_card(self) -> None:
        self.card_flag = " "
        cc = self.cc_card_num
        if cc in (LOW * 16, " " * 16) or cc == "0" * len(cc):
            self.ca["CDEMO-CARD-NUM"] = 0
            return
        if not is_numeric(cc):
            self.input_flag = "1"
            self.card_flag = "0"
            self.protect_rows = "1"
            if not self.error_msg:
                self.error_msg = "CARD ID FILTER,IF SUPPLIED MUST BE A 16 DIGIT NUMBER"
            self.ca["CDEMO-CARD-NUM"] = 0
            return
        self.ca.put("CDEMO-CARD-NUM", cc)
        self.card_flag = "1"

    def edit_array(self) -> None:
        if self.input_flag == "1":
            return
        count = sum(1 for s in self.select if s in ("S", "U"))
        more_than_1 = False
        if count > 1:
            self.input_flag = "1"
            self.error_msg = MORE_THAN_1_ACTION
            more_than_1 = True
            self.select_err = ["1" if s in ("S", "U") else "0" for s in self.select]
        self.i_selected = 0
        for i, s in enumerate(self.select, start=1):
            if s in ("S", "U"):
                self.i_selected = i
                if more_than_1 and self.error_msg == MORE_THAN_1_ACTION:
                    self.select_err[i - 1] = "1"
            elif s in (" ", LOW):
                pass
            else:
                self.input_flag = "1"
                self.select_err[i - 1] = "1"
                if not self.error_msg:
                    self.error_msg = "INVALID ACTION CODE"

    # 9500-FILTER-RECORDS
    def include(self, card) -> bool:
        if self.acct_flag == "1" and card["CARD-ACCT-ID"] != self.cc_acct_id:
            return False
        return not (self.card_flag == "1" and card["CARD-NUM"] != self.cc_card_num)

    def _file_error(self, resp: int) -> None:
        self.error_msg = file_error_message("READ", "CARDDAT", resp)

    def _read(self, fn) -> int:
        resp, raw = fn("CARDDAT")
        if raw is not None:
            self.card = CARD.wrap(raw)
        return resp

    # 9000-READ-FORWARD
    def read_forward(self) -> None:
        f, st = self.t.files, self.st
        st["WS-ALL-ROWS"] = LOW * 196
        f.startbr("CARDDAT", self.rid_cardnum)
        scrn = 0
        st["WS-CA-NEXT-PAGE-IND"] = "Y"
        while True:
            resp = self._read(f.readnext)
            card = self.card
            if resp in (0, 14):
                if self.include(card):
                    scrn += 1
                    self._set_row(scrn, card)
                    if scrn == 1:
                        st.put("WS-CA-FIRST-CARD-ACCT-ID", card["CARD-ACCT-ID"])
                        st["WS-CA-FIRST-CARD-NUM"] = card["CARD-NUM"]
                        if st["WS-CA-SCREEN-NUM"] == "0":
                            st["WS-CA-SCREEN-NUM"] = 1
                if scrn == ROWS:
                    st.put("WS-CA-LAST-CARD-ACCT-ID", card["CARD-ACCT-ID"])
                    st["WS-CA-LAST-CARD-NUM"] = card["CARD-NUM"]
                    resp = self._read(f.readnext)
                    card = self.card
                    if resp in (0, 14):
                        st["WS-CA-NEXT-PAGE-IND"] = "Y"
                        st.put("WS-CA-LAST-CARD-ACCT-ID", card["CARD-ACCT-ID"])
                        st["WS-CA-LAST-CARD-NUM"] = card["CARD-NUM"]
                    elif resp == 20:
                        st["WS-CA-NEXT-PAGE-IND"] = LOW
                        if not self.error_msg:
                            self.error_msg = "NO MORE RECORDS TO SHOW"
                    else:
                        self._file_error(resp)
                    break
            elif resp == 20:
                st["WS-CA-NEXT-PAGE-IND"] = LOW
                st.put("WS-CA-LAST-CARD-ACCT-ID", card["CARD-ACCT-ID"])
                st["WS-CA-LAST-CARD-NUM"] = card["CARD-NUM"]
                if not self.error_msg:
                    self.error_msg = "NO MORE RECORDS TO SHOW"
                if self._first_page() and scrn == 0:
                    self.error_msg = NO_RECORDS_FOUND
                break
            else:
                self._file_error(resp)
                break
        f.endbr("CARDDAT")

    # 9100-READ-BACKWARDS
    def read_backwards(self) -> None:
        f, st = self.t.files, self.st
        st["WS-ALL-ROWS"] = LOW * 196
        st["WS-CA-LAST-CARD-NUM"] = st["WS-CA-FIRST-CARD-NUM"]
        st.put("WS-CA-LAST-CARD-ACCT-ID", st["WS-CA-FIRST-CARD-ACCT-ID"])
        f.startbr("CARDDAT", self.rid_cardnum)
        scrn = ROWS + 1
        st["WS-CA-NEXT-PAGE-IND"] = "Y"
        resp = self._read(f.readprev)
        if resp in (0, 14):
            scrn -= 1
            while True:
                resp = self._read(f.readprev)
                card = self.card
                if resp in (0, 14):
                    if self.include(card):
                        self._set_row(scrn, card)
                        scrn -= 1
                        if scrn == 0:
                            st.put("WS-CA-FIRST-CARD-ACCT-ID", card["CARD-ACCT-ID"])
                            st["WS-CA-FIRST-CARD-NUM"] = card["CARD-NUM"]
                            break
                else:
                    self._file_error(resp)
                    break
        else:
            self._file_error(resp)
        f.endbr("CARDDAT")


def run_cocrdlic(t: Task) -> None:
    COCRDLIC(t).main()


FOUND_CARDS = "   Displaying requested details"
PROMPT_FOR_INPUT = "Please enter Account and Card Number"


class COCRDSLC(CcardProgram):
    """COCRDSLC (CCDL): card detail by card number; the account id is echoed, never used to read."""

    PGM, TRAN, MAPSET, MAP = "COCRDSLC", "CCDL", "COCRDSL", "CCRDSLA"

    def __init__(self, t: Task):
        super().__init__(t)
        self.acct_flag = self.card_flag = " "
        self.info_msg = ""
        self.cc_acct_id, self.cc_card_num = " " * 11, " " * 16
        self.card = CARD.wrap()

    def main(self) -> None:
        self.load_commarea()
        ca = self.ca
        if self.aid not in ("ENTER", "PF3"):
            self.aid = "ENTER"
        ctx = ca["CDEMO-PGM-CONTEXT"]
        if self.aid == "PF3":
            self.pf3_exit()
        elif ctx == "0" and ca["CDEMO-FROM-PROGRAM"] == "COCRDLIC":
            self.cc_acct_id = ca["CDEMO-ACCT-ID"]
            self.cc_card_num = ca["CDEMO-CARD-NUM"]
            self.read_data()
            self.send_map()
        elif ctx == "0":
            self.send_map()
        elif ctx == "1":
            self.process_inputs()
            if not self.input_error:
                self.read_data()
            self.send_map()
        else:
            self.send_plain_text("UNEXPECTED DATA SCENARIO")
        self.common_return()

    # 1000-SEND-MAP
    def send_map(self) -> None:
        m, ca, t = self.map, self.ca, self.t
        m.low()
        t.header(m, self.TRAN, self.PGM)
        if t.eibcalen == 0:
            self.info_msg = PROMPT_FOR_INPUT
        else:
            m["ACCTSID"] = LOW if ca.num("CDEMO-ACCT-ID") == 0 else self.cc_acct_id
            m["CARDSID"] = LOW if ca.num("CDEMO-CARD-NUM") == 0 else self.cc_card_num
            if self.info_msg == FOUND_CARDS:
                exp = self.card["CARD-EXPIRAION-DATE"]
                m["CRDNAME"] = self.card["CARD-EMBOSSED-NAME"]
                m["EXPMON"] = exp[5:7]
                m["EXPYEAR"] = exp[0:4]
                m["CRDSTCD"] = self.card["CARD-ACTIVE-STATUS"]
        if not self.info_msg.strip(" " + LOW):
            self.info_msg = PROMPT_FOR_INPUT
        m["ERRMSG"] = self.return_msg
        m["INFOMSG"] = self.info_msg
        # 1300-SETUP-SCREEN-ATTRS
        from_list = (
            ca["CDEMO-LAST-MAPSET"].rstrip() == "COCRDLI" and ca["CDEMO-FROM-PROGRAM"] == "COCRDLIC"
        )
        for f in ("ACCTSID", "CARDSID"):
            m.attr[f] = DFHBMPRF if from_list else DFHBMFSE
        if self.acct_flag in ("0", " "):
            m.cursor["ACCTSID"] = -1
        elif self.card_flag in ("0", " "):
            m.cursor["CARDSID"] = -1
        else:
            m.cursor["ACCTSID"] = -1
        if from_list:
            m.color["ACCTSID"] = m.color["CARDSID"] = DFHDFCOL
        reenter = ca["CDEMO-PGM-CONTEXT"] == "1"
        for flag, f in ((self.acct_flag, "ACCTSID"), (self.card_flag, "CARDSID")):
            if flag == "0":
                m.color[f] = DFHRED
            if flag == " " and reenter:
                m[f] = "*"
                m.color[f] = DFHRED
        m.color["INFOMSG"] = DFHNEUTR
        ca["CDEMO-PGM-CONTEXT"] = 1
        t.send_map(m, ("CURSOR", "ERASE", "FREEKB"))

    # 2000-PROCESS-INPUTS
    def process_inputs(self) -> None:
        m = self.map
        self.t.receive(m)
        self.acct_flag = self.card_flag = "1"
        acct, card = m["ACCTSID"], m["CARDSID"]
        self.cc_acct_id = LOW * 11 if acct.rstrip(" ") in ("*", "") else acct
        self.cc_card_num = LOW * 16 if card.rstrip(" ") in ("*", "") else card
        self.edit_account()
        self.edit_card()
        if self.acct_flag == " " and self.card_flag == " ":
            self.return_msg = "No input received"

    def edit_account(self) -> None:
        cc = self.cc_acct_id
        self.acct_flag = "0"
        if cc in (LOW * 11, " " * 11) or cc == "0" * len(cc):
            self.input_error = True
            self.acct_flag = " "
            self.return_msg = self.return_msg or "Account number not provided"
            self.ca["CDEMO-ACCT-ID"] = 0
        elif not is_numeric(cc):
            self.input_error = True
            self.return_msg = (
                self.return_msg or "ACCOUNT FILTER,IF SUPPLIED MUST BE A 11 DIGIT NUMBER"
            )
            self.ca["CDEMO-ACCT-ID"] = 0
        else:
            self.ca.put("CDEMO-ACCT-ID", cc)
            self.acct_flag = "1"

    def edit_card(self) -> None:
        cc = self.cc_card_num
        self.card_flag = "0"
        if cc in (LOW * 16, " " * 16) or cc == "0" * len(cc):
            self.input_error = True
            self.card_flag = " "
            self.return_msg = self.return_msg or "Card number not provided"
            self.ca["CDEMO-CARD-NUM"] = 0
        elif not is_numeric(cc):
            self.input_error = True
            self.return_msg = (
                self.return_msg or "CARD ID FILTER,IF SUPPLIED MUST BE A 16 DIGIT NUMBER"
            )
            self.ca["CDEMO-CARD-NUM"] = 0
        else:
            self.ca.put("CDEMO-CARD-NUM", cc)
            self.card_flag = "1"

    # 9100-GETCARD-BYACCTCARD
    def read_data(self) -> None:
        resp, raw = self.t.files.read("CARDDAT", self.cc_card_num)
        if raw is not None:
            self.card = CARD.wrap(raw)
        if resp == 0:
            self.info_msg = FOUND_CARDS
        elif resp == 13:
            self.input_error = True
            self.acct_flag = self.card_flag = "0"
            self.return_msg = self.return_msg or "Did not find cards for this search condition"
        else:
            self.input_error = True
            if not self.return_msg:
                self.acct_flag = "0"
            self.return_msg = file_error_message("READ", "CARDDAT", resp)


def run_cocrdslc(t: Task) -> None:
    COCRDSLC(t).main()


CCUP = Layout(
    "WS-THIS-PROGCOMMAREA (COCRDUPC)",
    X("CCUP-CHANGE-ACTION", 1),
    X("CCUP-OLD-ACCTID", 11),
    X("CCUP-OLD-CARDID", 16),
    X("CCUP-OLD-CVV-CD", 3),
    X("CCUP-OLD-CRDNAME", 50),
    X("CCUP-OLD-EXPYEAR", 4),
    X("CCUP-OLD-EXPMON", 2),
    X("CCUP-OLD-EXPDAY", 2),
    X("CCUP-OLD-CRDSTCD", 1),
    X("CCUP-NEW-ACCTID", 11),
    X("CCUP-NEW-CARDID", 16),
    X("CCUP-NEW-CVV-CD", 3),
    X("CCUP-NEW-CRDNAME", 50),
    X("CCUP-NEW-EXPYEAR", 4),
    X("CCUP-NEW-EXPMON", 2),
    X("CCUP-NEW-EXPDAY", 2),
    X("CCUP-NEW-CRDSTCD", 1),
    X("CARD-UPDATE-NUM", 16),
    N("CARD-UPDATE-ACCT-ID", 11),
    N("CARD-UPDATE-CVV-CD", 3),
    X("CARD-UPDATE-EMBOSSED-NAME", 50),
    X("CARD-UPDATE-EXPIRAION-DATE", 10),
    X("CARD-UPDATE-ACTIVE-STATUS", 1),
    X("FILLER", 59),
)
OLD_CARDDATA, NEW_CARDDATA = slice(31, 90), slice(120, 179)

DETAILS_FOUND = "Details of selected card shown above"
PROMPT_FOR_SEARCH_KEYS = "Please enter Account and Card Number"
PROMPT_FOR_CHANGES = "Update card details presented above."
PROMPT_FOR_CONFIRMATION = "Changes validated.Press F5 to save"
CONFIRM_UPDATE_SUCCESS = "Changes committed to database"
INFORM_FAILURE = "Changes unsuccessful. Please try again"
NO_CHANGES_DETECTED = "No change detected with respect to values fetched."
COULD_NOT_LOCK = "Could not lock record for update"
DATA_CHANGED = "Record changed by some one else. Please review"
UPDATE_FAILED = "Update of record failed"
ALPHA = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
UPPER = str.maketrans("abcdefghijklmnopqrstuvwxyz", "ABCDEFGHIJKLMNOPQRSTUVWXYZ")


class COCRDUPC(CcardProgram):
    """COCRDUPC (CCUP): card update; CCUP-CHANGE-ACTION drives fetch, edit, confirm, save."""

    PGM, TRAN, MAPSET, MAP = "COCRDUPC", "CCUP", "COCRDUP", "CCRDUPA"
    THIS_LEN = CCUP.length
    FLAGS = ("acct", "card", "name", "status", "mon", "year")

    def __init__(self, t: Task):
        super().__init__(t)
        self.flag = dict.fromkeys(self.FLAGS, " ")
        self.info_msg = ""
        self.cc_acct_id, self.cc_card_num = " " * 11, " " * 16
        self.card = CARD.wrap()

    @property
    def action(self) -> str:
        return self.st["CCUP-CHANGE-ACTION"]

    @action.setter
    def action(self, value: str) -> None:
        self.st["CCUP-CHANGE-ACTION"] = value

    def main(self) -> None:
        t = self.t
        self.load_commarea()
        ca = self.ca
        self.st = CCUP.wrap(self.this)
        if t.eibcalen == 0:
            self.st = CCUP.wrap()
            ca["CDEMO-PGM-CONTEXT"] = 0
            self.action = LOW
        aid, action, ctx = self.aid, self.action, ca["CDEMO-PGM-CONTEXT"]
        not_fetched = action in (LOW, " ")
        if not (
            aid in ("ENTER", "PF3")
            or (aid == "PF5" and action == "N")
            or (aid == "PF12" and not not_fetched)
        ):
            self.aid = aid = "ENTER"
        from_list_mapset = ca["CDEMO-LAST-MAPSET"].rstrip() == "COCRDLI"
        from_list = ca["CDEMO-FROM-PROGRAM"] == "COCRDLIC"
        if aid == "PF3" or (action in ("C", "L", "F") and from_list_mapset):
            self.aid = "PF3"
            frm_tran, frm_pgm = ca["CDEMO-FROM-TRANID"], ca["CDEMO-FROM-PROGRAM"]
            ca["CDEMO-TO-TRANID"] = self.MENU_TRAN if is_blank(frm_tran) else frm_tran
            ca["CDEMO-TO-PROGRAM"] = self.MENU_PGM if is_blank(frm_pgm) else frm_pgm
            ca["CDEMO-FROM-TRANID"] = self.TRAN
            ca["CDEMO-FROM-PROGRAM"] = self.PGM
            if from_list_mapset:
                ca["CDEMO-ACCT-ID"] = 0
                ca["CDEMO-CARD-NUM"] = 0
            ca["CDEMO-USER-TYPE"] = "U"
            ca["CDEMO-PGM-CONTEXT"] = 0
            ca["CDEMO-LAST-MAPSET"] = self.MAPSET
            ca["CDEMO-LAST-MAP"] = self.MAP
            t.syncpoint()
            t.xctl(ca["CDEMO-TO-PROGRAM"], ca.raw)
        elif (ctx == "0" or aid == "PF12") and from_list:
            ca["CDEMO-PGM-CONTEXT"] = 1
            self.flag["acct"] = self.flag["card"] = "1"
            self.cc_acct_id = ca["CDEMO-ACCT-ID"]
            self.cc_card_num = ca["CDEMO-CARD-NUM"]
            self.read_data()
            self.action = "S"
            self.send_map()
        elif (not_fetched and ctx == "0") or (
            ca["CDEMO-FROM-PROGRAM"] == self.MENU_PGM and ctx != "1"
        ):
            self.st = CCUP.wrap(CCUP.wrap().raw[:-59] + self.st.raw[-59:])
            self.send_map()
            ca["CDEMO-PGM-CONTEXT"] = 1
            self.action = LOW
        elif action in ("C", "L", "F"):
            self.st = CCUP.wrap(CCUP.wrap().raw[:-59] + self.st.raw[-59:])
            ca["CDEMO-ACCT-ID"] = 0
            ca["CDEMO-CARD-NUM"] = 0
            ca["CDEMO-PGM-CONTEXT"] = 0
            self.send_map()
            ca["CDEMO-PGM-CONTEXT"] = 1
            self.action = LOW
        else:
            self.process_inputs()
            self.decide_action()
            self.send_map()
        self.this = self.st.raw
        self.common_return()

    # 1100-RECEIVE-MAP
    def process_inputs(self) -> None:
        m, st = self.map, self.st
        self.t.receive(m)
        for f in (
            "ACCTID",
            "CARDID",
            "CVV-CD",
            "CRDNAME",
            "EXPYEAR",
            "EXPMON",
            "EXPDAY",
            "CRDSTCD",
        ):
            st[f"CCUP-NEW-{f}"] = ""
        starred = {
            f: m[f].rstrip(" ") in ("*", "")
            for f in ("ACCTSID", "CARDSID", "CRDNAME", "CRDSTCD", "EXPMON", "EXPYEAR")
        }
        self.cc_acct_id = LOW * 11 if starred["ACCTSID"] else m["ACCTSID"]
        st["CCUP-NEW-ACCTID"] = self.cc_acct_id
        self.cc_card_num = LOW * 16 if starred["CARDSID"] else m["CARDSID"]
        st["CCUP-NEW-CARDID"] = self.cc_card_num
        for fld, new in (("CRDNAME", "CRDNAME"), ("CRDSTCD", "CRDSTCD")):
            st[f"CCUP-NEW-{new}"] = LOW * len(m[fld]) if starred[fld] else m[fld]
        st["CCUP-NEW-EXPDAY"] = m["EXPDAY"]
        for fld in ("EXPMON", "EXPYEAR"):
            st[f"CCUP-NEW-{fld}"] = LOW * len(m[fld]) if starred[fld] else m[fld]
        self.edit_map_inputs()

    # 1200-EDIT-MAP-INPUTS
    def edit_map_inputs(self) -> None:
        st, ca = self.st, self.ca
        if self.action in (LOW, " "):
            self.edit_account()
            self.edit_card()
            st.raw = st.raw[: NEW_CARDDATA.start] + LOW * 59 + st.raw[NEW_CARDDATA.stop :]
            if self.flag["acct"] == " " and self.flag["card"] == " ":
                self.return_msg = "No input received"
            return
        self.info_msg = DETAILS_FOUND
        self.flag["acct"] = self.flag["card"] = "1"
        ca.put("CDEMO-ACCT-ID", st["CCUP-OLD-ACCTID"])
        ca.put("CDEMO-CARD-NUM", st["CCUP-OLD-CARDID"])
        if st.raw[NEW_CARDDATA].upper() == st.raw[OLD_CARDDATA].upper():
            self.return_msg = NO_CHANGES_DETECTED
        if self.return_msg == NO_CHANGES_DETECTED or self.action in ("N", "C"):
            for k in ("name", "status", "mon", "year"):
                self.flag[k] = "1"
            return
        self.action = "E"
        self.edit_name()
        self.edit_status()
        self.edit_month()
        self.edit_year()
        if not self.input_error:
            self.action = "N"

    def _error(self, flag: str, value: str, msg: str) -> None:
        self.input_error = True
        self.flag[flag] = value
        self.return_msg = self.return_msg or msg

    def edit_account(self) -> None:
        cc = self.cc_acct_id
        self.flag["acct"] = "0"
        if cc in (LOW * 11, " " * 11) or cc == "0" * 11:
            self._error("acct", " ", "Account number not provided")
            self.ca["CDEMO-ACCT-ID"] = 0
            self.st["CCUP-NEW-ACCTID"] = LOW * 11
        elif not is_numeric(cc):
            self._error("acct", "0", "ACCOUNT FILTER,IF SUPPLIED MUST BE A 11 DIGIT NUMBER")
            self.ca["CDEMO-ACCT-ID"] = 0
            self.st["CCUP-NEW-ACCTID"] = LOW * 11
        else:
            self.ca.put("CDEMO-ACCT-ID", cc)
            self.st["CCUP-NEW-ACCTID"] = cc
            self.flag["acct"] = "1"

    def edit_card(self) -> None:
        cc = self.cc_card_num
        self.flag["card"] = "0"
        if cc in (LOW * 16, " " * 16) or cc == "0" * 16:
            self._error("card", " ", "Card number not provided")
            self.ca["CDEMO-CARD-NUM"] = 0
            self.st["CCUP-NEW-CARDID"] = "0" * 16
        elif not is_numeric(cc):
            self._error("card", "0", "CARD ID FILTER,IF SUPPLIED MUST BE A 16 DIGIT NUMBER")
            self.ca["CDEMO-CARD-NUM"] = 0
            self.st["CCUP-NEW-CARDID"] = LOW * 16
        else:
            self.ca.put("CDEMO-CARD-NUM", cc)
            self.st["CCUP-NEW-CARDID"] = cc
            self.flag["card"] = "1"

    def edit_name(self) -> None:
        name = self.st["CCUP-NEW-CRDNAME"]
        self.flag["name"] = "0"
        if name in (LOW * 50, " " * 50, "0" * 50):
            self._error("name", " ", "Card name not provided")
        elif name.translate(str.maketrans(ALPHA, " " * len(ALPHA))).strip(" "):
            self._error("name", "0", "Card name can only contain alphabets and spaces")
        else:
            self.flag["name"] = "1"

    def edit_status(self) -> None:
        stcd = self.st["CCUP-NEW-CRDSTCD"]
        self.flag["status"] = "0"
        if stcd in (LOW, " ", "0"):
            self._error("status", " ", "Card Active Status must be Y or N")
        elif stcd in ("Y", "N"):
            self.flag["status"] = "1"
        else:
            self._error("status", "0", "Card Active Status must be Y or N")

    def edit_month(self) -> None:
        mon = self.st["CCUP-NEW-EXPMON"]
        self.flag["mon"] = "0"
        if mon in (LOW * 2, "  ", "00"):
            self._error("mon", " ", "Card expiry month must be between 1 and 12")
        elif mon.isdigit() and 1 <= int(mon) <= 12:
            self.flag["mon"] = "1"
        else:
            self._error("mon", "0", "Card expiry month must be between 1 and 12")

    def edit_year(self) -> None:
        year = self.st["CCUP-NEW-EXPYEAR"]
        if year in (LOW * 4, " " * 4, "0000"):
            self._error("year", " ", "Invalid card expiry year")
            return
        self.flag["year"] = "0"
        if year.isdigit() and 1950 <= int(year) <= 2099:
            self.flag["year"] = "1"
        else:
            self._error("year", "0", "Invalid card expiry year")

    # 2000-DECIDE-ACTION
    def decide_action(self) -> None:
        action, ca = self.action, self.ca
        if action in (LOW, " ") or self.aid == "PF12":
            if self.flag["acct"] == "1" and self.flag["card"] == "1":
                self.read_data()
                if self.info_msg == DETAILS_FOUND:
                    self.action = "S"
        elif action == "S":
            if not (self.input_error or self.return_msg == NO_CHANGES_DETECTED):
                self.action = "N"
        elif action == "E":
            pass
        elif action == "N" and self.aid == "PF5":
            self.write_processing()
            self.action = {COULD_NOT_LOCK: "L", UPDATE_FAILED: "F", DATA_CHANGED: "S"}.get(
                self.return_msg, "C"
            )
        elif action == "N":
            pass
        elif action == "C":
            self.action = "S"
            if is_blank(ca["CDEMO-FROM-TRANID"]):
                ca["CDEMO-ACCT-ID"] = 0
                ca["CDEMO-CARD-NUM"] = 0
                ca["CDEMO-ACCT-STATUS"] = LOW
        else:
            abend = "0001" + self.PGM + " " * 50 + "UNEXPECTED DATA SCENARIO".ljust(72)
            self.t.send_text(abend)
            self.t.abend("9999")

    # 3000-SEND-MAP
    def send_map(self) -> None:
        m, ca, st, t = self.map, self.ca, self.st, self.t
        action = self.action
        m.low()
        t.header(m, self.TRAN, self.PGM)
        reenter = ca["CDEMO-PGM-CONTEXT"] == "1"
        if ca["CDEMO-PGM-CONTEXT"] != "0":  # 3200-SETUP-SCREEN-VARS
            m["ACCTSID"] = LOW if self.cc_acct_id == "0" * 11 else self.cc_acct_id
            m["CARDSID"] = LOW if self.cc_card_num == "0" * 16 else self.cc_card_num
            if action in (LOW, " "):
                for f in ("CRDNAME", "CRDSTCD", "EXPDAY", "EXPMON", "EXPYEAR"):
                    m[f] = LOW
            elif action in ("E", "N", "C", "L", "F") and action != "S":
                m["CRDNAME"] = st["CCUP-NEW-CRDNAME"]
                m["CRDSTCD"] = st["CCUP-NEW-CRDSTCD"]
                m["EXPMON"] = st["CCUP-NEW-EXPMON"]
                m["EXPYEAR"] = st["CCUP-NEW-EXPYEAR"]
                m["EXPDAY"] = st["CCUP-OLD-EXPDAY"]
            else:
                m["CRDNAME"] = st["CCUP-OLD-CRDNAME"]
                m["CRDSTCD"] = st["CCUP-OLD-CRDSTCD"]
                m["EXPDAY"] = st["CCUP-OLD-EXPDAY"]
                m["EXPMON"] = st["CCUP-OLD-EXPMON"]
                m["EXPYEAR"] = st["CCUP-OLD-EXPYEAR"]
        # 3250-SETUP-INFOMSG
        if ca["CDEMO-PGM-CONTEXT"] == "0" or action in (LOW, " "):
            self.info_msg = PROMPT_FOR_SEARCH_KEYS
        elif action in ("S", "E", "N", "C", "L", "F"):
            self.info_msg = {
                "S": DETAILS_FOUND,
                "E": PROMPT_FOR_CHANGES,
                "N": PROMPT_FOR_CONFIRMATION,
                "C": CONFIRM_UPDATE_SUCCESS,
                "L": INFORM_FAILURE,
                "F": INFORM_FAILURE,
            }[action]
        elif not self.info_msg.strip(" " + LOW):
            self.info_msg = PROMPT_FOR_SEARCH_KEYS
        m["INFOMSG"] = self.info_msg
        m["ERRMSG"] = self.return_msg
        # 3300-SETUP-SCREEN-ATTRS
        details = ("CRDNAME", "CRDSTCD", "EXPMON", "EXPYEAR")
        keys_attr, detail_attr = {
            "S": (DFHBMPRF, DFHBMFSE),
            "E": (DFHBMPRF, DFHBMFSE),
            "N": (DFHBMPRF, DFHBMPRF),
            "C": (DFHBMPRF, DFHBMPRF),
        }.get(action, (DFHBMFSE, DFHBMPRF))
        for f in ("ACCTSID", "CARDSID"):
            m.attr[f] = keys_attr
        for f in details:
            m.attr[f] = detail_attr
        fl = self.flag
        if self.info_msg == DETAILS_FOUND or self.return_msg == NO_CHANGES_DETECTED:
            m.cursor["CRDNAME"] = -1
        else:
            for k, f in (
                ("acct", "ACCTSID"),
                ("card", "CARDSID"),
                ("name", "CRDNAME"),
                ("status", "CRDSTCD"),
                ("mon", "EXPMON"),
                ("year", "EXPYEAR"),
            ):
                if fl[k] in ("0", " "):
                    m.cursor[f] = -1
                    break
            else:
                m.cursor["ACCTSID"] = -1
        if ca["CDEMO-LAST-MAPSET"].rstrip() == "COCRDLI":
            m.color["ACCTSID"] = m.color["CARDSID"] = DFHDFCOL
        for k, f in (("acct", "ACCTSID"), ("card", "CARDSID")):
            if fl[k] == "0":
                m.color[f] = DFHRED
            if fl[k] == " " and reenter:
                m[f] = "*"
                m.color[f] = DFHRED
        if action == "E":
            for k, f in (
                ("name", "CRDNAME"),
                ("status", "CRDSTCD"),
                ("mon", "EXPMON"),
                ("year", "EXPYEAR"),
            ):
                if fl[k] == "0":
                    m.color[f] = DFHRED
                if fl[k] == " ":
                    m[f] = "*"
                    m.color[f] = DFHRED
        m.color["EXPDAY"] = DFHBMDAR
        m.attr["INFOMSG"] = DFHBMDAR if not self.info_msg.strip(" " + LOW) else DFHBMBRY
        if self.info_msg == PROMPT_FOR_CONFIRMATION:
            m.attr["FKEYSC"] = DFHBMBRY
        t.send_map(m, ("CURSOR", "ERASE", "FREEKB"))

    # 9000-READ-DATA
    def read_data(self) -> None:
        st = self.st
        for f in (
            "ACCTID",
            "CARDID",
            "CVV-CD",
            "CRDNAME",
            "EXPYEAR",
            "EXPMON",
            "EXPDAY",
            "CRDSTCD",
        ):
            st[f"CCUP-OLD-{f}"] = ""
        st["CCUP-OLD-ACCTID"] = self.cc_acct_id
        st["CCUP-OLD-CARDID"] = self.cc_card_num
        resp, raw = self.t.files.read("CARDDAT", self.cc_card_num)
        if raw is not None:
            self.card = CARD.wrap(raw)
        if resp == 0:
            self.info_msg = DETAILS_FOUND
        elif resp == 13:
            self.input_error = True
            self.flag["acct"] = self.flag["card"] = "0"
            self.return_msg = self.return_msg or "Did not find cards for this search condition"
        else:
            self.input_error = True
            if not self.return_msg:
                self.flag["acct"] = "0"
            self.return_msg = file_error_message("READ", "CARDDAT", resp)
        if self.info_msg == DETAILS_FOUND:
            card = self.card
            exp = card["CARD-EXPIRAION-DATE"]
            st["CCUP-OLD-CVV-CD"] = card["CARD-CVV-CD"]
            st["CCUP-OLD-CRDNAME"] = card["CARD-EMBOSSED-NAME"].translate(UPPER)
            st["CCUP-OLD-EXPYEAR"], st["CCUP-OLD-EXPMON"] = exp[0:4], exp[5:7]
            st["CCUP-OLD-EXPDAY"] = exp[8:10]
            st["CCUP-OLD-CRDSTCD"] = card["CARD-ACTIVE-STATUS"]

    # 9200-WRITE-PROCESSING
    def write_processing(self) -> None:
        st, f = self.st, self.t.files
        resp, raw = f.read("CARDDAT", self.cc_card_num, update=True)
        if resp != 0:
            self.input_error = True
            self.return_msg = self.return_msg or COULD_NOT_LOCK
            return
        card = CARD.wrap(raw)
        exp = card["CARD-EXPIRAION-DATE"]
        name = card["CARD-EMBOSSED-NAME"].translate(UPPER)
        current = (
            card["CARD-CVV-CD"],
            name,
            exp[0:4],
            exp[5:7],
            exp[8:10],
            card["CARD-ACTIVE-STATUS"],
        )
        old = tuple(
            st[f"CCUP-OLD-{k}"]
            for k in ("CVV-CD", "CRDNAME", "EXPYEAR", "EXPMON", "EXPDAY", "CRDSTCD")
        )
        if current != old:  # 9300-CHECK-CHANGE-IN-REC
            self.return_msg = DATA_CHANGED
            for k, v in zip(
                ("CVV-CD", "CRDNAME", "EXPYEAR", "EXPMON", "EXPDAY", "CRDSTCD"),
                current,
                strict=True,
            ):
                st[f"CCUP-OLD-{k}"] = v
            return
        for k in ("NUM", "EMBOSSED-NAME", "EXPIRAION-DATE", "ACTIVE-STATUS"):
            st[f"CARD-UPDATE-{k}"] = ""
        st.put("CARD-UPDATE-NUM", st["CCUP-NEW-CARDID"])
        st.put("CARD-UPDATE-ACCT-ID", self.cc_acct_id)
        # CCUP-NEW-CVV-CD is never filled: its spaces reach the file unchanged (ruling D-CRD-01)
        st.put("CARD-UPDATE-CVV-CD", st["CCUP-NEW-CVV-CD"])
        st["CARD-UPDATE-EMBOSSED-NAME"] = st["CCUP-NEW-CRDNAME"]
        st["CARD-UPDATE-EXPIRAION-DATE"] = (
            st["CCUP-NEW-EXPYEAR"] + "-" + st["CCUP-NEW-EXPMON"] + "-" + st["CCUP-NEW-EXPDAY"]
        )
        st["CARD-UPDATE-ACTIVE-STATUS"] = st["CCUP-NEW-CRDSTCD"]
        if f.rewrite("CARDDAT", st.raw[179:]) != 0:
            self.return_msg = UPDATE_FAILED


def run_cocrdupc(t: Task) -> None:
    COCRDUPC(t).main()
