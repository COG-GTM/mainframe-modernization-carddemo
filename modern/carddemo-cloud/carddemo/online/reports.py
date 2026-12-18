"""CORPT00C (CR00): submit the TRANREPT batch job through the JOBS transient data queue."""

from __future__ import annotations

import datetime as dt

from ..cics import DFHGREEN, Task
from ..cobol import encode_zoned, fit, is_blank, numval
from ..dates import csutldtc
from .base import INVALID_KEY, SimpleProgram


def job_lines(start: str, end: str) -> list[str]:
    """JOB-DATA-1 up to and including the /*EOF line, each 80 bytes."""
    lines = [
        "//TRNRPT00 JOB 'TRAN REPORT',CLASS=A,MSGCLASS=0,",
        "// NOTIFY=&SYSUID",
        "//*",
        "//JOBLIB JCLLIB ORDER=('AWS.M2.CARDDEMO.PROC')",
        "//*",
        "//STEP10 EXEC PROC=TRANREPT",
        "//*",
        "//STEP05R.SYMNAMES DD *",
        "TRAN-CARD-NUM,263,16,ZD",
        "TRAN-PROC-DT,305,10,CH",
        f"PARM-START-DATE,C'{start}'",
        f"PARM-END-DATE,C'{end}'",
        "/*",
        "//STEP10R.DATEPARM DD *",
        f"{start} {end}",
        "/*",
        "/*EOF",
    ]
    return [line.ljust(80) for line in lines]


class CORPT00C(SimpleProgram):
    PGM, TRAN, MAP = "CORPT00C", "CR00", "CORPT0A"
    DATE_FIELDS = (
        ("SDTMM", "Start Date - Month", 2),
        ("SDTDD", "Start Date - Day", 2),
        ("SDTYYYY", "Start Date - Year", 4),
        ("EDTMM", "End Date - Month", 2),
        ("EDTDD", "End Date - Day", 2),
        ("EDTYYYY", "End Date - Year", 4),
    )

    def main_para(self) -> None:
        self.enter()
        if self.ca["CDEMO-PGM-CONTEXT"] != "1":
            self.ca["CDEMO-PGM-CONTEXT"] = 1
            self.map.low()
            self.map.cursor["MONTHLY"] = -1
            self.send_screen()
        else:
            self.receive_screen()
            if self.t.eibaid == "ENTER":
                self.process_enter_key()
            elif self.t.eibaid == "PF3":
                self.ca["CDEMO-TO-PROGRAM"] = "COMEN01C"
                self.return_to_prev_screen()
            else:
                self.fail(INVALID_KEY, "MONTHLY")
        self.common_return()

    def send_screen(self) -> None:
        """SEND-TRNRPT-SCREEN ends with GO TO RETURN-TO-CICS."""
        super().send_screen()
        self.common_return()

    def process_enter_key(self) -> None:
        m, now = self.map, self.t.now
        if not is_blank(m["MONTHLY"]):
            name = "Monthly"
            start = f"{now.year:04d}-{now.month:02d}-01"
            y, mo = (now.year + 1, 1) if now.month == 12 else (now.year, now.month + 1)
            last = dt.date(y, mo, 1) - dt.timedelta(days=1)
            self.submit_job_to_intrdr(name, start, last.isoformat())
        elif not is_blank(m["YEARLY"]):
            name = "Yearly"
            self.submit_job_to_intrdr(name, f"{now.year:04d}-01-01", f"{now.year:04d}-12-31")
        elif not is_blank(m["CUSTOM"]):
            name = "Custom"
            start, end = self.edit_custom_dates()
            if not self.err:
                self.submit_job_to_intrdr(name, start, end)
        else:
            self.fail("Select a report type to print report...", "MONTHLY")
        if not self.err:
            self.initialize_all_fields()
            self.map.color["ERRMSG"] = DFHGREEN
            self.message = f"{name} report submitted for printing ..."
            self.send_screen()

    def edit_custom_dates(self) -> tuple[str, str]:
        m = self.map
        for f, label, _ in self.DATE_FIELDS:
            if is_blank(m[f]):
                self.fail(f"{label} can NOT be empty...", f)
                break
        for f, _, n in self.DATE_FIELDS:
            m[f] = encode_zoned(fit(numval(m[f], currency=True), n, 0, False), n, 0, False)
        for f, which, limit in (
            ("SDTMM", "Start Date - Not a valid Month...", "12"),
            ("SDTDD", "Start Date - Not a valid Day...", "31"),
            ("EDTMM", "End Date - Not a valid Month...", "12"),
            ("EDTDD", "End Date - Not a valid Day...", "31"),
        ):
            if m[f] > limit:
                self.fail(which, f)
        start = f"{m['SDTYYYY']}-{m['SDTMM']}-{m['SDTDD']}"
        end = f"{m['EDTYYYY']}-{m['EDTMM']}-{m['EDTDD']}"
        for d, label, f in ((start, "Start Date", "SDTMM"), (end, "End Date", "EDTMM")):
            sev, msg = csutldtc(self.t.ceedays, d)
            if sev != "0000" and msg != "2513":
                self.fail(f"{label} - Not a valid date...", f)
        return start, end

    def submit_job_to_intrdr(self, name: str, start: str, end: str) -> None:
        c = self.map["CONFIRM"]
        if is_blank(c):
            self.fail(f"Please confirm to print the {name} report...", "CONFIRM")
        if c in ("Y", "y"):
            pass
        elif c in ("N", "n"):
            self.initialize_all_fields()
            self.err = True
            self.send_screen()
        else:
            self.fail(f'"{c.split(" ")[0]}" is not a valid value to confirm...', "CONFIRM")
        for line in job_lines(start, end):
            if self.t.writeq_td("JOBS", line) != 0:
                self.fail("Unable to Write TDQ (JOBS)...", "MONTHLY")

    def initialize_all_fields(self) -> None:
        m = self.map
        m.cursor["MONTHLY"] = -1
        for f in (
            "MONTHLY",
            "YEARLY",
            "CUSTOM",
            "SDTMM",
            "SDTDD",
            "SDTYYYY",
            "EDTMM",
            "EDTDD",
            "EDTYYYY",
            "CONFIRM",
        ):
            m[f] = " "
        self.message = ""


def run_corpt00c(t: Task) -> None:
    CORPT00C(t).main_para()
