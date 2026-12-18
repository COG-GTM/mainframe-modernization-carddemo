from __future__ import annotations

from ..cics import MapBuf, Task
from ..cobol import Layout, is_blank
from ..copybooks import COMMAREA

THANK_YOU = "Thank you for using CardDemo application...      "
INVALID_KEY = "Invalid key pressed. Please see below...         "


class SimpleProgram:
    """Shared shape of the CO* programs written in the WS-ERR-FLG / WS-MESSAGE style."""

    PGM = ""
    TRAN = ""
    MAP = ""
    LAYOUT: Layout = COMMAREA

    def __init__(self, t: Task):
        self.t = t
        self.ca = self.LAYOUT.wrap()
        self.map = MapBuf(self.MAP)
        self.err = False
        self.message = ""

    def fail(self, message: str, cursor: str | None = None) -> None:
        """MOVE 'Y' TO WS-ERR-FLG, the message [, MOVE -1 TO <cursor>L], then the send."""
        self.err = True
        self.message = message
        if cursor:
            self.map.cursor[cursor] = -1
        self.send_screen()

    def send_screen(self) -> None:
        self.t.header(self.map, self.TRAN, self.PGM)
        self.map["ERRMSG"] = self.message
        self.t.send_map(self.map)

    def receive_screen(self) -> None:
        self.t.receive(self.map)

    def return_to_prev_screen(self) -> None:
        if is_blank(self.ca["CDEMO-TO-PROGRAM"]):
            self.ca["CDEMO-TO-PROGRAM"] = "COSGN00C"
        self.ca["CDEMO-FROM-TRANID"] = self.TRAN
        self.ca["CDEMO-FROM-PROGRAM"] = self.PGM
        self.ca["CDEMO-PGM-CONTEXT"] = 0
        self.t.xctl(self.ca["CDEMO-TO-PROGRAM"], self.ca.raw)

    def back_to(self, default: str) -> None:
        """PF3: return to CDEMO-FROM-PROGRAM, or ``default`` when it is blank."""
        frm = self.ca["CDEMO-FROM-PROGRAM"]
        self.ca["CDEMO-TO-PROGRAM"] = default if is_blank(frm) else frm
        self.return_to_prev_screen()

    def enter(self) -> bool:
        """MAIN-PARA prologue: False when there is no COMMAREA (back to sign-on)."""
        if self.t.eibcalen == 0:
            self.ca["CDEMO-TO-PROGRAM"] = "COSGN00C"
            self.return_to_prev_screen()
        self.ca = self.t.dfhcommarea(self.LAYOUT)
        return True

    def common_return(self) -> None:
        self.t.return_(self.TRAN, self.ca.raw)
