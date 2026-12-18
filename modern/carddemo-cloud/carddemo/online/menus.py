"""COMEN01C (main menu, CM00) and COADM01C (admin menu, CA00).

The option tables are COMEN02Y / COADM02Y: (number, name, program, user type).
"""

from __future__ import annotations

from ..cics import DFHGREEN, MapBuf, Task
from ..cobol import is_numeric, move_to_numeric
from .base import INVALID_KEY

MAIN_MENU = [
    (1, "Account View", "COACTVWC", "U"),
    (2, "Account Update", "COACTUPC", "U"),
    (3, "Credit Card List", "COCRDLIC", "U"),
    (4, "Credit Card View", "COCRDSLC", "U"),
    (5, "Credit Card Update", "COCRDUPC", "U"),
    (6, "Transaction List", "COTRN00C", "U"),
    (7, "Transaction View", "COTRN01C", "U"),
    (8, "Transaction Add", "COTRN02C", "U"),
    (9, "Transaction Reports", "CORPT00C", "U"),
    (10, "Bill Payment", "COBIL00C", "U"),
]
ADMIN_MENU = [
    (1, "User List (Security)", "COUSR00C", ""),
    (2, "User Add (Security)", "COUSR01C", ""),
    (3, "User Update (Security)", "COUSR02C", ""),
    (4, "User Delete (Security)", "COUSR03C", ""),
]


class Menu:
    PGM = TRAN = MAP = ""
    OPTIONS: list[tuple[int, str, str, str]] = []
    ADMIN_CHECK = False

    def __init__(self, t: Task):
        from ..copybooks import COMMAREA

        self.t = t
        self.ca = COMMAREA.wrap()
        self.map = MapBuf(self.MAP)
        self.err = False
        self.message = ""

    def main_para(self) -> None:
        if self.t.eibcalen == 0:
            self.ca["CDEMO-FROM-PROGRAM"] = "COSGN00C"
            self.return_to_signon_screen()
        from ..copybooks import COMMAREA

        self.ca = self.t.dfhcommarea(COMMAREA)
        if self.ca["CDEMO-PGM-CONTEXT"] != "1":
            self.ca["CDEMO-PGM-CONTEXT"] = 1
            self.map.low()
            self.send_menu_screen()
        else:
            self.t.receive(self.map)
            if self.t.eibaid == "ENTER":
                self.process_enter_key()
            elif self.t.eibaid == "PF3":
                self.ca["CDEMO-TO-PROGRAM"] = "COSGN00C"
                self.return_to_signon_screen()
            else:
                self.err, self.message = True, INVALID_KEY
                self.send_menu_screen()
        self.t.return_(self.TRAN, self.ca.raw)

    def process_enter_key(self) -> None:
        opt_in = self.map["OPTION"]
        idx = len(opt_in)
        while not (opt_in[idx - 1] != " " or idx == 1):
            idx -= 1
        option_x = opt_in[:idx].rjust(2)[-2:].replace(" ", "0")
        option = move_to_numeric(option_x, 2)
        self.map["OPTION"] = option
        num = int(option) if is_numeric(option) else None
        if num is None or num > len(self.OPTIONS) or num == 0:
            self.err, self.message = True, "Please enter a valid option number..."
            self.send_menu_screen()
        if (
            self.ADMIN_CHECK
            and self.ca["CDEMO-USER-TYPE"] == "U"
            and num
            and 1 <= num <= len(self.OPTIONS)
            and self.OPTIONS[num - 1][3] == "A"
        ):
            self.err, self.message = True, "No access - Admin Only option... "
            self.send_menu_screen()
        if not self.err and num:
            name, pgm = self.OPTIONS[num - 1][1], self.OPTIONS[num - 1][2]
            if pgm[:5] != "DUMMY":
                self.ca["CDEMO-FROM-TRANID"] = self.TRAN
                self.ca["CDEMO-FROM-PROGRAM"] = self.PGM
                self.ca["CDEMO-PGM-CONTEXT"] = 0
                self.t.xctl(pgm, self.ca.raw)
            self.message = self.coming_soon(name)
            self.map.color["ERRMSG"] = DFHGREEN
            self.send_menu_screen()

    def coming_soon(self, name: str) -> str:
        return f"This option {name.split(' ')[0]}is coming soon ..."

    def return_to_signon_screen(self) -> None:
        from ..cobol import is_blank

        if is_blank(self.ca["CDEMO-TO-PROGRAM"]):
            self.ca["CDEMO-TO-PROGRAM"] = "COSGN00C"
        self.t.xctl(self.ca["CDEMO-TO-PROGRAM"])

    def send_menu_screen(self) -> None:
        self.t.header(self.map, self.TRAN, self.PGM)
        self.build_menu_options()
        self.map["ERRMSG"] = self.message
        self.t.send_map(self.map, ("ERASE",))

    def build_menu_options(self) -> None:
        for num, name, _, _ in self.OPTIONS:
            self.map[f"OPTN{num:03d}"] = f"{num:02d}. {name.ljust(35)}"


class COMEN01C(Menu):
    PGM, TRAN, MAP = "COMEN01C", "CM00", "COMEN1A"
    OPTIONS = MAIN_MENU
    ADMIN_CHECK = True


class COADM01C(Menu):
    PGM, TRAN, MAP = "COADM01C", "CA00", "COADM1A"
    OPTIONS = ADMIN_MENU

    def coming_soon(self, name: str) -> str:
        return "This option is coming soon ..."
