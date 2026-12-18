"""COCRDLIC (CCLI): credit card list, seven rows per page, optional account/card filters."""
from __future__ import annotations

from decimal import Decimal

from ..cics import DFHBMDAR, DFHBMFSE, DFHDFCOL, DFHBMPRF, DFHBMPRO, DFHNEUTR, DFHRED, LOW, Task
from ..cobol import N, X, Layout, fit, is_numeric
from ..copybooks import CARD, COMMAREA
from .ccard import CcardProgram, file_error_message

ROWS = 7
INFORM_REC_ACTIONS = "TYPE S FOR DETAIL, U TO UPDATE ANY RECORD"
NO_RECORDS_FOUND = "NO RECORDS FOUND FOR THIS SEARCH CONDITION."
MORE_THAN_1_ACTION = "PLEASE SELECT ONLY ONE RECORD TO VIEW OR UPDATE"

# WS-THIS-PROGCOMMAREA: the 05 WS-SCREEN-DATA after the 10-levels is still a child of the 01
THIS = Layout(
    "WS-THIS-PROGCOMMAREA (COCRDLIC)",
    X("WS-CA-LAST-CARD-NUM", 16), N("WS-CA-LAST-CARD-ACCT-ID", 11),
    X("WS-CA-FIRST-CARD-NUM", 16), N("WS-CA-FIRST-CARD-ACCT-ID", 11),
    N("WS-CA-SCREEN-NUM", 1), N("WS-CA-LAST-PAGE-DISPLAYED", 1),
    X("WS-CA-NEXT-PAGE-IND", 1), X("WS-RETURN-FLAG", 1), X("WS-ALL-ROWS", 196))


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
        return self.st["WS-ALL-ROWS"][(i - 1) * 28: i * 28]

    def _set_row(self, i: int, card) -> None:
        rows = self.st["WS-ALL-ROWS"]
        row = card["CARD-ACCT-ID"] + card["CARD-NUM"] + card["CARD-ACTIVE-STATUS"]
        self.st["WS-ALL-ROWS"] = rows[:(i - 1) * 28] + row + rows[i * 28:]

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
            self.st.raw = t.commarea_in[n:n + THIS.length].ljust(THIS.length, LOW)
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
        elif aid == "PF3" or (ca["CDEMO-PGM-CONTEXT"] == "1"
                              and ca["CDEMO-FROM-PROGRAM"] != self.PGM):
            self.ca, self.st = COMMAREA.wrap(), THIS.wrap()
            self._reset()
            self.rid_cardnum = self.st["WS-CA-FIRST-CARD-NUM"]
            self.read_forward()
            self.send_map()
        elif aid == "PF8" and self.st["WS-CA-NEXT-PAGE-IND"] == "Y":
            self.rid_cardnum = self.st["WS-CA-LAST-CARD-NUM"]
            self.st["WS-CA-SCREEN-NUM"] = fit(Decimal(ord(self.st["WS-CA-SCREEN-NUM"]) & 0x0F) + 1, 1, 0, False)
            self.read_forward()
            self.send_map()
        elif aid == "PF7":
            self.rid_cardnum = self.st["WS-CA-FIRST-CARD-NUM"]
            self.st["WS-CA-SCREEN-NUM"] = fit(Decimal(ord(self.st["WS-CA-SCREEN-NUM"]) & 0x0F) - 1, 1, 0, False)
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
        if not (self.t.eibcalen == 0 or (ca["CDEMO-PGM-CONTEXT"] == "0"
                                         and ca["CDEMO-FROM-PROGRAM"] == self.MENU_PGM)):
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

    @staticmethod
    def _numeric_zero(text: str) -> bool:
        return all((ord(c) & 0x0F) == 0 for c in text)

    def edit_account(self) -> None:
        self.acct_flag = " "
        cc = self.cc_acct_id
        if cc in (LOW * 11, " " * 11) or self._numeric_zero(cc):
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
        if cc in (LOW * 16, " " * 16) or self._numeric_zero(cc):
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
        t = self.t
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
        from_list = ca["CDEMO-LAST-MAPSET"].rstrip() == "COCRDLI" and ca["CDEMO-FROM-PROGRAM"] == "COCRDLIC"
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
        if cc in (LOW * 11, " " * 11) or COCRDLIC._numeric_zero(cc):
            self.input_error = True
            self.acct_flag = " "
            self.return_msg = self.return_msg or "Account number not provided"
            self.ca["CDEMO-ACCT-ID"] = 0
        elif not is_numeric(cc):
            self.input_error = True
            self.return_msg = (self.return_msg
                               or "ACCOUNT FILTER,IF SUPPLIED MUST BE A 11 DIGIT NUMBER")
            self.ca["CDEMO-ACCT-ID"] = 0
        else:
            self.ca.put("CDEMO-ACCT-ID", cc)
            self.acct_flag = "1"

    def edit_card(self) -> None:
        cc = self.cc_card_num
        self.card_flag = "0"
        if cc in (LOW * 16, " " * 16) or COCRDLIC._numeric_zero(cc):
            self.input_error = True
            self.card_flag = " "
            self.return_msg = self.return_msg or "Card number not provided"
            self.ca["CDEMO-CARD-NUM"] = 0
        elif not is_numeric(cc):
            self.input_error = True
            self.return_msg = (self.return_msg
                               or "CARD ID FILTER,IF SUPPLIED MUST BE A 16 DIGIT NUMBER")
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
