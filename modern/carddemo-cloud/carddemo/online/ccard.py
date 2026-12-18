"""Shared shape of the CO*C programs written in the CC-WORK-AREA / WS-RETURN-MSG style
(COACTVWC, COACTUPC, COCRDLIC, COCRDSLC, COCRDUPC)."""

from __future__ import annotations

from ..cics import MapBuf, Task
from ..cobol import LOW, is_blank
from ..copybooks import COMMAREA

# CSSTRPFY YYYY-STORE-PFKEY: PF13-PF24 alias PF1-PF12
PF_ALIAS = {f"PF{i + 12}": f"PF{i}" for i in range(1, 13)}


def resp_x(resp: int) -> str:
    """MOVE WS-RESP-CD (S9(09) COMP) TO ERROR-RESP (X(10))."""
    return f"{abs(resp):09d}".ljust(10)


def file_error_message(op: str, file: str, resp: int, resp2: int = 0) -> str:
    """WS-FILE-ERROR-MESSAGE as moved into the 75-byte WS-RETURN-MSG."""
    msg = (
        f"File Error: {op:<8.8} on {file:<9.9} returned RESP {resp_x(resp)}"
        f",RESP2 {resp_x(resp2)}{'':5}"
    )
    return msg[:75]


class CcardProgram:
    PGM = TRAN = MAPSET = MAP = ""
    THIS_LEN = 12  # WS-THIS-PROGCOMMAREA
    MENU_PGM, MENU_TRAN = "COMEN01C", "CM00"

    def __init__(self, t: Task):
        self.t = t
        self.map = MapBuf(self.MAP)
        self.return_msg = ""
        self.input_error = False
        self.aid = PF_ALIAS.get(t.eibaid, t.eibaid)

    def load_commarea(self) -> None:
        """0000-MAIN "Store passed data if any".

        The FROM-PROGRAM/REENTER test reads CARDDEMO-COMMAREA *before* DFHCOMMAREA is copied
        into it, so it sees working storage's initial spaces and only EIBCALEN = 0 resets the
        COMMAREA (ruling D-ONL-01: preserved)."""
        t = self.t
        self.ca = COMMAREA.wrap()
        self.this = " " * self.THIS_LEN
        if t.eibcalen:
            self.ca = t.dfhcommarea(COMMAREA)
            n = COMMAREA.length
            # bytes past EIBCALEN are undefined storage; read as LOW-VALUES (ruling D-ONL-02)
            self.this = t.commarea_in[n : n + self.THIS_LEN].ljust(self.THIS_LEN, LOW)

    def pf3_exit(self) -> None:
        ca = self.ca
        frm_tran, frm_pgm = ca["CDEMO-FROM-TRANID"], ca["CDEMO-FROM-PROGRAM"]
        ca["CDEMO-TO-TRANID"] = self.MENU_TRAN if is_blank(frm_tran) else frm_tran
        ca["CDEMO-TO-PROGRAM"] = self.MENU_PGM if is_blank(frm_pgm) else frm_pgm
        ca["CDEMO-FROM-TRANID"] = self.TRAN
        ca["CDEMO-FROM-PROGRAM"] = self.PGM
        ca["CDEMO-USER-TYPE"] = "U"
        ca["CDEMO-PGM-CONTEXT"] = 0
        ca["CDEMO-LAST-MAPSET"] = self.MAPSET
        ca["CDEMO-LAST-MAP"] = self.MAP
        self.t.xctl(ca["CDEMO-TO-PROGRAM"], ca.raw)

    def send_plain_text(self, msg: str) -> None:
        self.t.send_text(msg.ljust(75)[:75])
        self.t.return_()

    def common_return(self) -> None:
        self.t.return_(self.TRAN, (self.ca.raw + self.this).ljust(2000))
