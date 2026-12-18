"""COSGN00C - sign-on (transaction CC00, map COSGN0A)."""

from __future__ import annotations

from ..cics import MapBuf, Task
from ..cobol import is_blank
from ..copybooks import COMMAREA, USRSEC
from .base import INVALID_KEY, THANK_YOU


class COSGN00C:
    PGM, TRAN = "COSGN00C", "CC00"

    def __init__(self, t: Task):
        self.t = t
        self.ca = COMMAREA.wrap()
        self.map = MapBuf("COSGN0A")
        self.err = False
        self.message = ""
        self.user_id = " " * 8
        self.user_pwd = " " * 8

    def main_para(self) -> None:
        if self.t.eibcalen == 0:
            self.map.low()
            self.map.cursor["USERID"] = -1
            self.send_signon_screen()
        elif self.t.eibaid == "ENTER":
            self.process_enter_key()
        elif self.t.eibaid == "PF3":
            self.message = THANK_YOU
            self.send_plain_text()
        else:
            self.err = True
            self.message = INVALID_KEY
            self.send_signon_screen()
        self.t.return_(self.TRAN, self.ca.raw)

    def process_enter_key(self) -> None:
        self.t.receive(self.map)
        if is_blank(self.map["USERID"]):
            self.err, self.message = True, "Please enter User ID ..."
            self.map.cursor["USERID"] = -1
            self.send_signon_screen()
        elif is_blank(self.map["PASSWD"]):
            self.err, self.message = True, "Please enter Password ..."
            self.map.cursor["PASSWD"] = -1
            self.send_signon_screen()
        self.user_id = self.map["USERID"].upper()
        self.ca["CDEMO-USER-ID"] = self.user_id
        self.user_pwd = self.map["PASSWD"].upper()
        if not self.err:
            self.read_user_sec_file()

    def send_signon_screen(self) -> None:
        self.populate_header_info()
        self.map["ERRMSG"] = self.message
        self.t.send_map(self.map)

    def send_plain_text(self) -> None:
        self.t.send_text(self.message.ljust(80))
        self.t.return_()

    def populate_header_info(self) -> None:
        self.t.header(self.map, self.TRAN, self.PGM)
        self.map["APPLID"] = self.t.applid
        self.map["SYSID"] = self.t.sysid

    def read_user_sec_file(self) -> None:
        resp, raw = self.t.files.read("USRSEC", self.user_id)
        if resp == 0:
            sec = USRSEC.wrap(raw)
            if sec["SEC-USR-PWD"] == self.user_pwd:
                self.ca["CDEMO-FROM-TRANID"] = self.TRAN
                self.ca["CDEMO-FROM-PROGRAM"] = self.PGM
                self.ca["CDEMO-USER-ID"] = self.user_id
                self.ca["CDEMO-USER-TYPE"] = sec["SEC-USR-TYPE"]
                self.ca["CDEMO-PGM-CONTEXT"] = 0
                target = "COADM01C" if self.ca["CDEMO-USER-TYPE"] == "A" else "COMEN01C"
                self.t.xctl(target, self.ca.raw)
            else:
                self.message = "Wrong Password. Try again ..."
                self.map.cursor["PASSWD"] = -1
                self.send_signon_screen()
        elif resp == 13:
            self.err, self.message = True, "User not found. Try again ..."
            self.map.cursor["USERID"] = -1
            self.send_signon_screen()
        else:
            self.err, self.message = True, "Unable to verify the User ..."
            self.map.cursor["USERID"] = -1
            self.send_signon_screen()


def run(t: Task) -> None:
    COSGN00C(t).main_para()
