"""COUSR00C (user list, CU00) and COTRN00C (transaction list, CT00).

Both programs share PROCESS-PF7/PF8-KEY, PROCESS-PAGE-FORWARD/BACKWARD and the
STARTBR/READNEXT/READPREV paragraphs line for line; they differ in the selection
codes, the key field and how a row is populated.
"""

from __future__ import annotations

from collections.abc import Callable

from ..cics import Task
from ..cobol import HIGH, LOW, N, X, edit, is_blank, is_numeric
from ..copybooks import TRAN as TRAN_REC
from ..copybooks import USRSEC, commarea_with
from .base import INVALID_KEY, SimpleProgram


def _blank(v: str) -> bool:
    return is_blank(v)


class _ListProgram(SimpleProgram):
    PREFIX = ""
    FILE = ""
    KEYLEN = 0
    REC = USRSEC
    KEYFIELD = ""
    ID = ""
    SEL: dict[str, str] = {}
    FIRST = LAST = SEL_FLG = SELECTED = ""
    row_id: Callable[[int], str]
    row_field: Callable[[str, int], str]
    populate_row: Callable[[int], None]
    INVALID_SEL = ""
    ROW_FIELDS: tuple[str, ...] = ()
    LOOKUP_ERR = ""
    PF3 = ""

    def __init__(self, t: Task):
        super().__init__(t)
        self.ca = self.LAYOUT.wrap()
        self.rec = self.REC.wrap()
        self.eof = False
        self.erase = True
        self.idx = 1

    def k(self, suffix: str) -> str:
        return f"CDEMO-{self.PREFIX}-{suffix}"

    def main_para(self) -> None:
        self.ca[self.k("NEXT-PAGE-FLG")] = "N"
        self.map.cursor[self.ID + "IN"] = -1
        self.enter()
        if self.ca["CDEMO-PGM-CONTEXT"] != "1":
            self.ca["CDEMO-PGM-CONTEXT"] = 1
            self.map.low()
            self.process_enter_key()
            self.send_screen()
        else:
            self.receive_screen()
            self.map.cursor[self.ID + "IN"] = -1  # every screen this task sends sets it
            aid = self.t.eibaid
            if aid == "ENTER":
                self.process_enter_key()
            elif aid == "PF3":
                self.ca["CDEMO-TO-PROGRAM"] = self.PF3
                self.return_to_prev_screen()
            elif aid == "PF7":
                self.process_pf7_key()
            elif aid == "PF8":
                self.process_pf8_key()
            else:
                self.err = True
                self.message = INVALID_KEY
                self.send_screen()
        self.common_return()

    def send_screen(self) -> None:
        self.t.header(self.map, self.TRAN, self.PGM)
        self.map["ERRMSG"] = self.message
        self.t.send_map(self.map, ("ERASE", "CURSOR") if self.erase else ("CURSOR",))

    def process_enter_key(self) -> None:
        flag, selected = " ", " "
        for i in range(1, 11):
            sel = self.map[f"SEL{i:04d}"]
            if sel != " " and sel != LOW:
                flag, selected = sel, self.map[self.row_id(i)]
                break
        self.ca[self.k(self.SEL_FLG)] = flag
        self.ca[self.k(self.SELECTED)] = selected
        flag, selected = self.ca[self.k(self.SEL_FLG)], self.ca[self.k(self.SELECTED)]
        if not _blank(flag) and not _blank(selected):
            target = self.SEL.get(flag)
            if target:
                self.ca["CDEMO-TO-PROGRAM"] = target
                self.ca["CDEMO-FROM-TRANID"] = self.TRAN
                self.ca["CDEMO-FROM-PROGRAM"] = self.PGM
                self.ca["CDEMO-PGM-CONTEXT"] = 0
                self.t.xctl(target, self.ca.raw)
            self.message = self.INVALID_SEL
        self.map.cursor[self.ID + "IN"] = -1  # after MOVE LOW-VALUES on first entry, too
        self.set_start_key()
        self.ca[self.k("PAGE-NUM")] = 0
        self.process_page_forward()
        if not self.err:
            self.map[self.ID + "IN"] = " "

    def set_start_key(self) -> None:
        v = self.map[self.ID + "IN"]
        self.rec[self.KEYFIELD] = LOW if _blank(v) else v

    def process_pf7_key(self) -> None:
        first = self.ca[self.k(self.FIRST)]
        self.rec[self.KEYFIELD] = LOW if _blank(first) else first
        self.ca[self.k("NEXT-PAGE-FLG")] = "Y"
        if self.ca.num(self.k("PAGE-NUM")) > 1:
            self.process_page_backward()
        else:
            self.message = "You are already at the top of the page..."
            self.erase = False
            self.send_screen()

    def process_pf8_key(self) -> None:
        last = self.ca[self.k(self.LAST)]
        self.rec[self.KEYFIELD] = HIGH if _blank(last) else last
        if self.ca[self.k("NEXT-PAGE-FLG")] == "Y":
            self.process_page_forward()
        else:
            self.message = "You are already at the bottom of the page..."
            self.erase = False
            self.send_screen()

    def _ok(self) -> bool:
        return not self.eof and not self.err

    def _page(self, delta: int) -> None:
        self.ca[self.k("PAGE-NUM")] = self.ca.num(self.k("PAGE-NUM")) + delta

    def process_page_forward(self) -> None:
        self.startbr()
        if self.err:
            return
        if self.t.eibaid not in ("ENTER", "PF7", "PF3"):
            self.readnext()
        if self._ok():
            for i in range(1, 11):
                self.initialize_row(i)
        self.idx = 1
        while not (self.idx >= 11 or self.eof or self.err):
            self.readnext()
            if self._ok():
                self.populate_row(self.idx)
                self.idx += 1
        if self._ok():
            self._page(1)
            self.readnext()
            self.ca[self.k("NEXT-PAGE-FLG")] = "Y" if self._ok() else "N"
        else:
            self.ca[self.k("NEXT-PAGE-FLG")] = "N"
            if self.idx > 1:
                self._page(1)
        self.endbr()
        self.map["PAGENUM"] = self.ca[self.k("PAGE-NUM")]
        self.map[self.ID + "IN"] = " "
        self.send_screen()

    def process_page_backward(self) -> None:
        self.startbr()
        if self.err:
            return
        if self.t.eibaid not in ("ENTER", "PF8"):
            self.readprev()
        if self._ok():
            for i in range(1, 11):
                self.initialize_row(i)
        self.idx = 10
        while not (self.idx <= 0 or self.eof or self.err):
            self.readprev()
            if self._ok():
                self.populate_row(self.idx)
                self.idx -= 1
        if self._ok():
            self.readprev()
            if self.ca[self.k("NEXT-PAGE-FLG")] == "Y":
                if self._ok() and self.ca.num(self.k("PAGE-NUM")) > 1:
                    self._page(-1)
                else:
                    self.ca[self.k("PAGE-NUM")] = 1
        self.endbr()
        self.map["PAGENUM"] = self.ca[self.k("PAGE-NUM")]
        self.send_screen()

    def initialize_row(self, i: int) -> None:
        for f in self.ROW_FIELDS:
            self.map[self.row_field(f, i)] = " "

    def startbr(self) -> None:
        resp = self.t.files.startbr(self.FILE, self.rec[self.KEYFIELD])
        if resp == 13:
            self.eof = True
            self.message = "You are at the top of the page..."
            self.send_screen()
        elif resp != 0:
            self.err = True
            self.message = self.LOOKUP_ERR
            self.send_screen()

    def _readbr(self, fn, end_message: str) -> None:
        resp, raw = fn(self.FILE)
        if raw is not None:
            self.rec = self.REC.wrap(raw)
        if resp in (0, 15):
            return
        if resp == 20:
            self.eof = True
            self.message = end_message
        else:
            self.err = True
            self.message = self.LOOKUP_ERR
        self.send_screen()

    def readnext(self) -> None:
        self._readbr(self.t.files.readnext, "You have reached the bottom of the page...")

    def readprev(self) -> None:
        self._readbr(self.t.files.readprev, "You have reached the top of the page...")

    def endbr(self) -> None:
        self.t.files.endbr(self.FILE)


class COUSR00C(_ListProgram):
    PGM, TRAN, MAP, PREFIX, FILE = "COUSR00C", "CU00", "COUSR0A", "CU00", "USRSEC"
    LAYOUT = commarea_with(
        "CARDDEMO-COMMAREA + CDEMO-CU00-INFO",
        X("CDEMO-CU00-USRID-FIRST", 8),
        X("CDEMO-CU00-USRID-LAST", 8),
        N("CDEMO-CU00-PAGE-NUM", 8),
        X("CDEMO-CU00-NEXT-PAGE-FLG", 1, "N"),
        X("CDEMO-CU00-USR-SEL-FLG", 1),
        X("CDEMO-CU00-USR-SELECTED", 8),
    )
    REC, KEYFIELD, ID = USRSEC, "SEC-USR-ID", "USRID"
    FIRST, LAST, SEL_FLG, SELECTED = "USRID-FIRST", "USRID-LAST", "USR-SEL-FLG", "USR-SELECTED"
    SEL = {"U": "COUSR02C", "u": "COUSR02C", "D": "COUSR03C", "d": "COUSR03C"}
    INVALID_SEL = "Invalid selection. Valid values are U and D"
    ROW_FIELDS = ("USRID", "FNAME", "LNAME", "UTYPE")
    LOOKUP_ERR = "Unable to lookup User..."
    PF3 = "COADM01C"

    def row_id(self, i: int) -> str:
        return f"USRID{i:02d}"

    def row_field(self, f: str, i: int) -> str:
        return f"{f}{i:02d}"

    def populate_row(self, i: int) -> None:
        r = self.rec
        self.map[f"USRID{i:02d}"] = r["SEC-USR-ID"]
        self.map[f"FNAME{i:02d}"] = r["SEC-USR-FNAME"]
        self.map[f"LNAME{i:02d}"] = r["SEC-USR-LNAME"]
        self.map[f"UTYPE{i:02d}"] = r["SEC-USR-TYPE"]
        if i == 1:
            self.ca["CDEMO-CU00-USRID-FIRST"] = r["SEC-USR-ID"]
        if i == 10:
            self.ca["CDEMO-CU00-USRID-LAST"] = r["SEC-USR-ID"]


class COTRN00C(_ListProgram):
    PGM, TRAN, MAP, PREFIX, FILE = "COTRN00C", "CT00", "COTRN0A", "CT00", "TRANSACT"
    LAYOUT = commarea_with(
        "CARDDEMO-COMMAREA + CDEMO-CT00-INFO",
        X("CDEMO-CT00-TRNID-FIRST", 16),
        X("CDEMO-CT00-TRNID-LAST", 16),
        N("CDEMO-CT00-PAGE-NUM", 8),
        X("CDEMO-CT00-NEXT-PAGE-FLG", 1, "N"),
        X("CDEMO-CT00-TRN-SEL-FLG", 1),
        X("CDEMO-CT00-TRN-SELECTED", 16),
    )
    REC, KEYFIELD, ID = TRAN_REC, "TRAN-ID", "TRNID"
    FIRST, LAST, SEL_FLG, SELECTED = "TRNID-FIRST", "TRNID-LAST", "TRN-SEL-FLG", "TRN-SELECTED"
    SEL = {"S": "COTRN01C", "s": "COTRN01C"}
    INVALID_SEL = "Invalid selection. Valid value is S"
    ROW_FIELDS = ("TRNID", "TDATE", "TDESC", "TAMT")
    LOOKUP_ERR = "Unable to lookup transaction..."
    PF3 = "COMEN01C"

    def row_id(self, i: int) -> str:
        return f"TRNID{i:02d}"

    def row_field(self, f: str, i: int) -> str:
        return f"TAMT{i:03d}" if f == "TAMT" else f"{f}{i:02d}"

    def set_start_key(self) -> None:
        v = self.map["TRNIDIN"]
        if _blank(v):
            self.rec["TRAN-ID"] = LOW
        elif is_numeric(v):
            self.rec["TRAN-ID"] = v
        else:
            self.err = True
            self.message = "Tran ID must be Numeric ..."
            self.send_screen()

    def populate_row(self, i: int) -> None:
        r = self.rec
        amt = edit(r.num("TRAN-AMT"), "+99999999.99")
        ts = r["TRAN-ORIG-TS"]
        date = f"{ts[5:7]}/{ts[8:10]}/{ts[2:4]}"
        self.map[f"TRNID{i:02d}"] = r["TRAN-ID"]
        self.map[f"TDATE{i:02d}"] = date
        self.map[f"TDESC{i:02d}"] = r["TRAN-DESC"]
        self.map[f"TAMT{i:03d}"] = amt
        if i == 1:
            self.ca["CDEMO-CT00-TRNID-FIRST"] = r["TRAN-ID"]
        if i == 10:
            self.ca["CDEMO-CT00-TRNID-LAST"] = r["TRAN-ID"]


def run_cousr00c(t: Task) -> None:
    COUSR00C(t).main_para()


def run_cotrn00c(t: Task) -> None:
    COTRN00C(t).main_para()
