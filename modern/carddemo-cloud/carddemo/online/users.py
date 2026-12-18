"""COUSR01C (add), COUSR02C (update) and COUSR03C (delete) security users."""

from __future__ import annotations

from ..cics import DFHGREEN, DFHNEUTR, DFHRED, Task
from ..cobol import N, X, is_blank
from ..copybooks import USRSEC, commarea_with
from .base import INVALID_KEY, SimpleProgram


def _cu(prefix: str):
    return commarea_with(
        f"CARDDEMO-COMMAREA + CDEMO-{prefix}-INFO",
        X(f"CDEMO-{prefix}-USRID-FIRST", 8),
        X(f"CDEMO-{prefix}-USRID-LAST", 8),
        N(f"CDEMO-{prefix}-PAGE-NUM", 8),
        X(f"CDEMO-{prefix}-NEXT-PAGE-FLG", 1, "N"),
        X(f"CDEMO-{prefix}-USR-SEL-FLG", 1),
        X(f"CDEMO-{prefix}-USR-SELECTED", 8),
    )


class COUSR01C(SimpleProgram):
    PGM, TRAN, MAP = "COUSR01C", "CU01", "COUSR1A"

    def main_para(self) -> None:
        self.enter()
        if self.ca["CDEMO-PGM-CONTEXT"] != "1":
            self.ca["CDEMO-PGM-CONTEXT"] = 1
            self.map.low()
            self.map.cursor["FNAME"] = -1
            self.send_screen()
        else:
            self.receive_screen()
            aid = self.t.eibaid
            if aid == "ENTER":
                self.process_enter_key()
            elif aid == "PF3":
                self.ca["CDEMO-TO-PROGRAM"] = "COADM01C"
                self.return_to_prev_screen()
            elif aid == "PF4":
                self.clear_current_screen()
            else:
                self.fail(INVALID_KEY, "FNAME")
        self.common_return()

    def process_enter_key(self) -> None:
        m = self.map
        for field, label in (
            ("FNAME", "First Name"),
            ("LNAME", "Last Name"),
            ("USERID", "User ID"),
            ("PASSWD", "Password"),
            ("USRTYPE", "User Type"),
        ):
            if is_blank(m[field]):
                self.fail(f"{label} can NOT be empty...", field)
                break
        else:
            m.cursor["FNAME"] = -1
        if not self.err:
            sec = USRSEC.wrap()
            sec["SEC-USR-ID"] = m["USERID"]
            sec["SEC-USR-FNAME"] = m["FNAME"]
            sec["SEC-USR-LNAME"] = m["LNAME"]
            sec["SEC-USR-PWD"] = m["PASSWD"]
            sec["SEC-USR-TYPE"] = m["USRTYPE"]
            self.write_user_sec_file(sec)

    def write_user_sec_file(self, sec) -> None:
        resp = self.t.files.write("USRSEC", sec.raw)
        if resp == 0:
            self.initialize_all_fields()
            self.map.color["ERRMSG"] = DFHGREEN
            self.message = f"User {sec['SEC-USR-ID'].split(' ')[0]} has been added ..."
            self.send_screen()
        elif resp in (14, 15):
            self.fail("User ID already exist...", "USERID")
        else:
            self.fail("Unable to Add User...", "FNAME")

    def clear_current_screen(self) -> None:
        self.initialize_all_fields()
        self.send_screen()

    def initialize_all_fields(self) -> None:
        self.map.cursor["FNAME"] = -1
        for f in ("USERID", "FNAME", "LNAME", "PASSWD", "USRTYPE"):
            self.map[f] = " "
        self.message = ""


class _UserMaint(SimpleProgram):
    """COUSR02C and COUSR03C share MAIN-PARA, lookup and clear logic."""

    PREFIX = ""
    PF5 = ""
    FIELDS: tuple[str, ...] = ()
    PROMPT = ""

    def main_para(self) -> None:
        self.LAYOUT = _cu(self.PREFIX)
        self.ca = self.LAYOUT.wrap()
        self.enter()
        if self.ca["CDEMO-PGM-CONTEXT"] != "1":
            self.ca["CDEMO-PGM-CONTEXT"] = 1
            self.map.low()
            self.map.cursor["USRIDIN"] = -1
            selected = self.ca[f"CDEMO-{self.PREFIX}-USR-SELECTED"]
            if not is_blank(selected):
                self.map["USRIDIN"] = selected
                self.process_enter_key()
            self.send_screen()
        else:
            self.receive_screen()
            aid = self.t.eibaid
            if aid == "ENTER":
                self.process_enter_key()
            elif aid == "PF3":
                self.pf3()
            elif aid == "PF4":
                self.clear_current_screen()
            elif aid == "PF5":
                getattr(self, self.PF5)()
            elif aid == "PF12":
                self.ca["CDEMO-TO-PROGRAM"] = "COADM01C"
                self.return_to_prev_screen()
            else:
                self.fail(INVALID_KEY)
        self.common_return()

    def pf3(self) -> None:
        self.back_to("COADM01C")

    def process_enter_key(self) -> None:
        self.map.cursor["USRIDIN"] = -1  # both branches of the EVALUATE
        if is_blank(self.map["USRIDIN"]):
            self.fail("User ID can NOT be empty...")
        if not self.err:
            for f in self.FIELDS:
                self.map[f] = " "
            self.sec = USRSEC.wrap()
            self.sec["SEC-USR-ID"] = self.map["USRIDIN"]
            self.read_user_sec_file()
        if not self.err:
            for f in self.FIELDS:
                self.map[f] = self.sec[
                    {
                        "FNAME": "SEC-USR-FNAME",
                        "LNAME": "SEC-USR-LNAME",
                        "PASSWD": "SEC-USR-PWD",
                        "USRTYPE": "SEC-USR-TYPE",
                    }[f]
                ]
            self.send_screen()

    def read_user_sec_file(self) -> None:
        resp, raw = self.t.files.read("USRSEC", self.sec["SEC-USR-ID"], update=True)
        if raw is not None:
            self.sec = USRSEC.wrap(raw)
        if resp == 0:
            self.message = self.PROMPT
            self.map.color["ERRMSG"] = DFHNEUTR
            self.send_screen()
        elif resp == 13:
            self.fail("User ID NOT found...", "USRIDIN")
        else:
            self.fail("Unable to lookup User...", "FNAME")

    def clear_current_screen(self) -> None:
        self.initialize_all_fields()
        self.send_screen()

    def initialize_all_fields(self) -> None:
        self.map.cursor["USRIDIN"] = -1
        for f in ("USRIDIN",) + self.FIELDS:
            self.map[f] = " "
        self.message = ""


class COUSR02C(_UserMaint):
    PGM, TRAN, MAP, PREFIX, PF5 = "COUSR02C", "CU02", "COUSR2A", "CU02", "update_user_info"
    FIELDS = ("FNAME", "LNAME", "PASSWD", "USRTYPE")
    PROMPT = "Press PF5 key to save your updates ..."

    def pf3(self) -> None:
        self.update_user_info()
        self.back_to("COADM01C")

    def update_user_info(self) -> None:
        m = self.map
        for field, label in (
            ("USRIDIN", "User ID"),
            ("FNAME", "First Name"),
            ("LNAME", "Last Name"),
            ("PASSWD", "Password"),
            ("USRTYPE", "User Type"),
        ):
            if is_blank(m[field]):
                self.fail(f"{label} can NOT be empty...", field)
                break
        else:
            m.cursor["FNAME"] = -1
        if self.err:
            return
        self.sec = USRSEC.wrap()
        self.sec["SEC-USR-ID"] = m["USRIDIN"]
        self.read_user_sec_file()
        modified = False
        for field, name in (
            ("FNAME", "SEC-USR-FNAME"),
            ("LNAME", "SEC-USR-LNAME"),
            ("PASSWD", "SEC-USR-PWD"),
            ("USRTYPE", "SEC-USR-TYPE"),
        ):
            if m[field] != self.sec[name][: len(m[field])].ljust(len(m[field])):
                self.sec[name] = m[field]
                modified = True
        if modified:
            self.update_user_sec_file()
        else:
            self.message = "Please modify to update ..."
            self.map.color["ERRMSG"] = DFHRED
            self.send_screen()

    def update_user_sec_file(self) -> None:
        resp = self.t.files.rewrite("USRSEC", self.sec.raw)
        if resp == 0:
            self.message = f"User {self.sec['SEC-USR-ID'].split(' ')[0]} has been updated ..."
            self.map.color["ERRMSG"] = DFHGREEN
            self.send_screen()
        elif resp == 13:
            self.fail("User ID NOT found...", "USRIDIN")
        else:
            self.fail("Unable to Update User...", "FNAME")


class COUSR03C(_UserMaint):
    PGM, TRAN, MAP, PREFIX, PF5 = "COUSR03C", "CU03", "COUSR3A", "CU03", "delete_user_info"
    FIELDS = ("FNAME", "LNAME", "USRTYPE")
    PROMPT = "Press PF5 key to delete this user ..."

    def delete_user_info(self) -> None:
        self.map.cursor["USRIDIN"] = -1  # both branches of the EVALUATE
        if is_blank(self.map["USRIDIN"]):
            self.fail("User ID can NOT be empty...")
        if not self.err:
            self.sec = USRSEC.wrap()
            self.sec["SEC-USR-ID"] = self.map["USRIDIN"]
            self.read_user_sec_file()
            self.delete_user_sec_file()

    def delete_user_sec_file(self) -> None:
        resp = self.t.files.delete("USRSEC")
        if resp == 0:
            self.initialize_all_fields()
            self.message = f"User {self.sec['SEC-USR-ID'].split(' ')[0]} has been deleted ..."
            self.map.color["ERRMSG"] = DFHGREEN
            self.send_screen()
        elif resp == 13:
            self.fail("User ID NOT found...", "USRIDIN")
        else:
            self.fail("Unable to Update User...", "FNAME")


def run_cousr01c(t: Task) -> None:
    COUSR01C(t).main_para()


def run_cousr02c(t: Task) -> None:
    COUSR02C(t).main_para()


def run_cousr03c(t: Task) -> None:
    COUSR03C(t).main_para()
