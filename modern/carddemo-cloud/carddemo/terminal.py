"""A CICS region for the browser.

Each browser session is a 3270 terminal: the server keeps its RETURN TRANSID and COMMAREA
(never the client), runs the ported program for that transaction, follows XCTLs inside the
task as CICS does, and turns the BMS screen into a view model the web UI renders. Transaction
ids come only from the programs' own RETURN TRANSID, so a browser cannot jump to a
transaction the COBOL flow would not have led it to, and nothing but sign-on runs until
COSGN00C has accepted a USRSEC user id and password (ruling D-API-03).
"""

from __future__ import annotations

import re
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from .cics import AIDS, COLOR_NAMES, MAPS, NOTFND, Files, Task, TaskResult, run_program
from .cobol import is_blank
from .copybooks import COMMAREA, datasets
from .online import MAP_OF, PROGRAMS
from .online.cards import THIS as CCLI_THIS
from .online.lists import COTRN00C, COUSR00C
from .store import DocumentStore

# CARDDEMO.CSD: DEFINE TRANSACTION(...) PROGRAM(...)
TRANSACTIONS = {
    "CAUP": "COACTUPC",
    "CAVW": "COACTVWC",
    "CA00": "COADM01C",
    "CB00": "COBIL00C",
    "CCDL": "COCRDSLC",
    "CCLI": "COCRDLIC",
    "CCUP": "COCRDUPC",
    "CC00": "COSGN00C",
    "CM00": "COMEN01C",
    "CR00": "CORPT00C",
    "CT00": "COTRN00C",
    "CT01": "COTRN01C",
    "CT02": "COTRN02C",
    "CU00": "COUSR00C",
    "CU01": "COUSR01C",
    "CU02": "COUSR02C",
    "CU03": "COUSR03C",
}
HEADER_FIELDS = {"TRNNAME", "PGMNAME", "CURDATE", "CURTIME", "TITLE01", "TITLE02"}
MESSAGE_FIELDS = {"ERRMSG": "error", "INFOMSG": "info"}
SESSION_IDLE_SECONDS = 15 * 60
MAX_SESSIONS = 1000
# List programs' input-validation literals (COCRDLIC 2210/2220-EDIT, COTRN00C PROCESS-ENTER-KEY)
INPUT_REJECTED = {
    "ACCOUNT FILTER,IF SUPPLIED MUST BE A 11 DIGIT NUMBER",
    "CARD ID FILTER,IF SUPPLIED MUST BE A 16 DIGIT NUMBER",
    "Tran ID must be Numeric ...",
}
MAX_XCTL = 10
WRITE_CMDS = {"WRITE", "REWRITE", "DELETE"}


class RegionError(Exception):
    pass


class SessionExpired(RegionError):
    pass


class ScreenSuperseded(RegionError):
    pass


@dataclass
class Session:
    transid: str | None = None
    commarea: str | None = None
    user: str | None = None
    user_type: str | None = None
    view: dict | None = None
    held: dict[str, str] = field(default_factory=dict)
    screen: str = ""
    touched: float = field(default_factory=time.monotonic)


def paging(program: str, commarea: str | None) -> dict | None:
    """Pager state of the list programs, read from the COMMAREA they returned."""
    if not commarea:
        return None
    if program in ("COTRN00C", "COUSR00C"):
        layout = COTRN00C.LAYOUT if program == "COTRN00C" else COUSR00C.LAYOUT
        prefix = "CDEMO-CT00" if program == "COTRN00C" else "CDEMO-CU00"
        ca = layout.wrap(commarea[: layout.length].ljust(layout.length))
        page_text = ca[f"{prefix}-PAGE-NUM"]
        page = int(page_text) if page_text.isdigit() else 0
        return {
            "page": page,
            "has_prev": page > 1,
            "has_next": ca[f"{prefix}-NEXT-PAGE-FLG"] == "Y",
        }
    if program == "COCRDLIC":
        n = COMMAREA.length
        st = CCLI_THIS.wrap(commarea[n : n + CCLI_THIS.length].ljust(CCLI_THIS.length))
        screen = st["WS-CA-SCREEN-NUM"]
        page = int(screen) if screen.isdigit() else 0
        # WS-CA-SCREEN-NUM is PIC 9(1): the tenth page shows as 0 and can still go back
        wrapped = page == 0 and not is_blank(st["WS-CA-FIRST-CARD-NUM"])
        return {
            "page": page,
            "has_prev": page > 1 or wrapped,
            "has_next": st["WS-CA-NEXT-PAGE-IND"] == "Y",
        }
    return None


def decode_attr(dynamic: str, static: list[str]) -> dict:
    """3270 attribute byte (EBCDIC bits) set by the program, else the BMS ATTRB."""
    if dynamic:
        b = ord(dynamic[0])
        display = b & 0x0C
        return {
            "protected": bool(b & 0x20),
            "numeric": bool(b & 0x10),
            "bright": display == 0x08,
            "dark": display == 0x0C,
            "mdt": bool(b & 0x01),
        }
    return {
        "protected": "UNPROT" not in static,
        "numeric": "NUM" in static,
        "bright": "BRT" in static,
        "dark": "DRK" in static,
        "mdt": "FSET" in static,
    }


def held_fields(screen) -> dict[str, str]:
    """Fields whose modified-data tag is on: a 3270 sends them back on the next AID even when
    protected (DFHBMPRF, ASKIP+FSET) or dark, so the server returns them for the browser."""
    held = {}
    for f in MAPS[screen.map]["fields"]:
        if decode_attr(screen.fields.get(f["name"] + "A", ""), f["attrb"])["mdt"]:
            held[f["name"]] = screen.fields.get(f["name"] + "O", "")
    return held


def parse_keys(text: str) -> list[dict]:
    """'ENTER=Continue  F3=Back  F5=SaveF12=Cancel' -> [{aid, label}] (BMS '&&' is '&')."""
    marks = list(re.finditer(r"(ENTER|F\d{1,2})=", text))
    keys = []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        aid = "ENTER" if m[1] == "ENTER" else "PF" + m[1][1:]
        keys.append({"aid": aid, "label": text[m.end() : end].strip().replace("&&", "&")})
    return keys


def _label(text: str) -> str:
    return re.sub(r"[\s:.]+$", "", text.strip()).strip()


def build_view(screen, program: str, transid: str | None, commarea: str | None) -> dict:
    """BMS map + the program's output into rows, an optional table, messages and keys."""
    bms = MAPS[screen.map]
    items = []
    for lit in bms["literals"]:
        if lit["initial"].strip():
            items.append(
                {
                    "kind": "literal",
                    "row": lit["row"],
                    "col": lit["col"],
                    "text": lit["initial"].replace("&&", "&"),
                    "color": (lit.get("color") or "").lower(),
                }
            )
    header, messages, keys_text, fkey_fields = {}, {"error": "", "info": ""}, [], []
    for f in bms["fields"]:
        name = f["name"]
        value = screen.fields.get(name + "O", "")
        attr = decode_attr(screen.fields.get(name + "A", ""), f["attrb"])
        if name in HEADER_FIELDS or name in ("APPLID", "SYSID"):
            header[name.lower()] = value.strip()
        elif name in MESSAGE_FIELDS:
            messages[MESSAGE_FIELDS[name]] = value.strip()
            color = COLOR_NAMES.get(screen.fields.get(name + "C", ""), "")
            messages[MESSAGE_FIELDS[name] + "_color"] = color or (f.get("color") or "").lower()
        elif name.startswith("FKEY"):
            if not attr["dark"]:
                fkey_fields.append(value or f.get("initial", ""))
        elif attr["dark"] and attr["protected"]:
            continue
        else:
            color = COLOR_NAMES.get(
                screen.fields.get(name + "C", ""), (f.get("color") or "").lower()
            )
            items.append(
                {
                    "kind": "field",
                    "row": f["row"],
                    "col": f["col"],
                    "name": name,
                    "length": f["length"],
                    "value": "" if attr["dark"] else value,
                    "color": color,
                    "input": not attr["protected"],
                    "secret": attr["dark"],
                    "numeric": attr["numeric"],
                    "bright": attr["bright"],
                    "mdt": attr["mdt"],
                }
            )
    rows: dict[int, list[dict]] = {}
    for it in items:
        if it["row"] <= 3:
            continue
        if it["kind"] == "literal" and it["row"] >= 23 and "=" in it["text"]:
            keys_text.append(it["text"])
            continue
        rows.setdefault(it["row"], []).append(it)
    title = next(
        (
            it["text"].strip()
            for it in sorted(rows.get(4, []), key=lambda i: i["col"])
            if it["kind"] == "literal"
        ),
        "Sign-on",
    )
    rows.pop(4, None) if title != "Sign-on" else None
    ordered = [sorted(rows[r], key=lambda i: i["col"]) for r in sorted(rows)]
    for line in ordered:
        last_literal, part = None, 0
        for it in line:
            if it["kind"] == "literal":
                if re.search(r"[A-Za-z]", it["text"]):
                    last_literal, part = _label(it["text"]), 0
            else:
                part += 1
                base = last_literal or it["name"]
                it["label"] = base if part == 1 else f"{base} part {part}"
    table = _table(ordered)
    keys = parse_keys("  ".join(keys_text + fkey_fields))
    if not any(k["aid"] == "ENTER" for k in keys):
        keys.insert(0, {"aid": "ENTER", "label": "Enter"})
    pager = paging(program, commarea)
    if pager:
        for k in keys:
            if k["aid"] == "PF7":
                k["disabled"] = not pager["has_prev"]
            if k["aid"] == "PF8":
                k["disabled"] = not pager["has_next"]
    return {
        "kind": "map",
        "map": screen.map,
        "mapset": screen.mapset,
        "program": program,
        "transid": transid,
        "title": title,
        "header": header,
        "messages": messages,
        "rows": [line for line in ordered if line],
        "table": table,
        "keys": keys,
        "cursor": screen.cursor,
        "pager": pager,
    }


def _table(ordered: list[list[dict]]) -> dict | None:
    """Rows whose fields all carry the same row index (TRNID01, TDATE01, ...) form a table;
    the column headers are the literals of the nearest non-rule row above it."""

    def index(line):
        fields = [it for it in line if it["kind"] == "field"]
        found = {
            re.search(r"(\d+)$", it["name"])[1].lstrip("0")
            for it in fields
            if re.search(r"\d+$", it["name"])
        }
        return (
            found.pop()
            if len(fields) >= 2
            and len(found) == 1
            and all(re.search(r"\d+$", it["name"]) for it in fields)
            else None
        )

    idx = [i for i, line in enumerate(ordered) if index(line)]
    if len(idx) < 3:
        return None
    first, last = idx[0], idx[-1]
    header_line = next(
        (
            ordered[i]
            for i in range(first - 1, -1, -1)
            if any(it["kind"] == "literal" and it["text"].strip("- ") for it in ordered[i])
        ),
        [],
    )
    columns = []
    for it in [i for i in ordered[first] if i["kind"] == "field"]:
        lo, hi = it["col"], it["col"] + it["length"]
        best = max(
            (lit for lit in header_line if lit["kind"] == "literal"),
            key=lambda lit: min(hi, lit["col"] + len(lit["text"])) - max(lo, lit["col"]),
            default=None,
        )
        columns.append(best["text"].strip() if best else it["name"])
    body = []
    for line in ordered[first : last + 1]:
        cells = [it for it in line if it["kind"] == "field"]
        for c, name in zip(cells, columns, strict=False):
            c["label"] = f"{name} row {index(line)}"
        body.append(cells)
    for i in range(first, last + 1):
        ordered[i] = []
    if header_line:
        header_line.clear()
    for line in ordered:  # the rule row under the header
        if line and all(it["kind"] == "literal" and not it["text"].strip("- ") for it in line):
            line.clear()
    return {"columns": columns, "rows": body}


class Region:
    """One CICS region over a document store; one lock serialises tasks (QR TCB)."""

    def __init__(self, store: DocumentStore, clock: Callable[[], datetime] = datetime.now):
        self.store = store
        self.datasets = datasets()
        self.clock = clock
        self.sessions: dict[str, Session] = {}
        self.lock = threading.RLock()
        self.sessions_lock = threading.Lock()  # sessions are looked up outside the task lock

    # -- sessions
    def session(self, sid: str | None) -> tuple[str, Session]:
        with self.sessions_lock:
            now = time.monotonic()
            for k in [
                k for k, s in self.sessions.items() if now - s.touched > SESSION_IDLE_SECONDS
            ]:
                del self.sessions[k]
            if sid and sid in self.sessions:
                s = self.sessions[sid]
                s.touched = now
                return sid, s
            while len(self.sessions) >= MAX_SESSIONS:
                oldest = min(
                    self.sessions,
                    key=lambda k: (self.sessions[k].user is not None, self.sessions[k].touched),
                )
                del self.sessions[oldest]
            sid = secrets.token_urlsafe(32)
            self.sessions[sid] = Session()
            return sid, self.sessions[sid]

    def task(self, program: str, aid: str, commarea: str | None, maps_in=None) -> TaskResult:
        files = Files(self.store, self.datasets)
        return run_program(
            PROGRAMS[program], Task(program, files, aid, commarea, maps_in, self.clock())
        )

    # -- the terminal
    def converse_as(
        self,
        sid: str,
        s: Session,
        aid: str,
        fields: dict[str, str] | None,
        screen: str | None = None,
    ) -> tuple[str, dict]:
        """converse for the session still registered under sid. Sign-on moves it to a new
        sid inside the task lock, so no request holding the old sid sees the signed-on screen."""
        with self.lock:
            if self.sessions.get(sid) is not s:
                raise SessionExpired(sid)
            if screen is not None and screen != s.screen:  # answered from another tab
                raise ScreenSuperseded(sid)
            was_signed_on = bool(s.user)
            view = self.converse(s, aid, fields)
            if s.user and not was_signed_on:
                with self.sessions_lock:
                    self.sessions.pop(sid, None)
                    sid = secrets.token_urlsafe(32)
                    self.sessions[sid] = s
            return sid, view

    def converse(self, s: Session, aid: str, fields: dict[str, str] | None) -> dict:
        if aid not in AIDS:
            raise RegionError(f"unknown AID {aid!r}")
        with self.lock:
            s.screen = secrets.token_urlsafe(8)
            program = TRANSACTIONS.get(s.transid or "CC00", "COSGN00C")
            commarea = s.commarea if s.transid else None
            if program != "COSGN00C" and not s.user:
                program, commarea = "COSGN00C", None
            maps_in = None
            if fields is not None and s.view and s.view.get("kind") == "map":
                allowed = {it["name"]: it["length"] for it in _inputs(s.view)}
                values = {
                    k.upper(): str(v)[: allowed[k.upper()]]
                    for k, v in fields.items()
                    if k.upper() in allowed
                }
                maps_in = {s.view["map"]: {**s.held, **values}}
            res = self.task(program, aid, commarea, maps_in)
            hops = 0
            while res.xctl:
                hops += 1
                if res.xctl not in PROGRAMS or hops > MAX_XCTL:
                    s.transid = s.commarea = s.user = None
                    s.view = {
                        "kind": "abend",
                        "abend": "PGMIDERR",
                        "program": res.xctl,
                        "message": f"Program {res.xctl} is not available",
                    }
                    return s.view
                if res.program == "COSGN00C" and res.commarea:
                    ca = COMMAREA.wrap(res.commarea[: COMMAREA.length])
                    s.user, s.user_type = ca["CDEMO-USER-ID"].strip(), ca["CDEMO-USER-TYPE"]
                res = self.task(res.xctl, aid, res.commarea)
            if res.abend:
                s.transid = s.commarea = s.user = None
                s.view = {
                    "kind": "abend",
                    "abend": res.abend,
                    "program": res.program,
                    "message": f"Transaction abended with code {res.abend}",
                }
                return s.view
            if res.program == "COSGN00C":
                s.user = s.user_type = None
            if res.return_transid:
                s.transid, s.commarea = res.return_transid.strip(), res.commarea
            else:
                s.transid = s.commarea = s.user = None
            s.held = held_fields(res.screens[-1]) if res.screens else {}
            if res.screens:
                s.view = build_view(res.screens[-1], res.program, s.transid, s.commarea)
                s.view["texts"] = res.texts
            else:
                s.view = {
                    "kind": "text",
                    "texts": [t.rstrip() for t in res.texts],
                    "program": res.program,
                    "ended": s.transid is None,
                }
            s.view["signed_on"] = bool(s.user)
            s.view["user"] = s.user
            return s.view

    # -- inquiry programs driven for the REST API
    def inquire(self, program: str, inputs: dict[str, str] | None, page: int = 1) -> dict:
        """Run an inquiry program the way a user would: first entry from the main menu,
        ENTER with the search fields, then PF8 for each further page."""
        ca = COMMAREA.wrap()
        ca["CDEMO-FROM-TRANID"], ca["CDEMO-FROM-PROGRAM"] = "CM00", "COMEN01C"
        ca["CDEMO-USER-ID"], ca["CDEMO-USER-TYPE"] = "RESTAPI", "U"
        ca["CDEMO-PGM-CONTEXT"] = 0
        mp = MAP_OF[program]
        steps: list[tuple[str, dict[str, str] | None]] = [("ENTER", None)]
        if inputs:
            steps.append(("ENTER", inputs))
        steps += [("PF8", {})] * (page - 1)
        commarea: str | None = ca.raw
        events: list = []
        held: dict[str, str] = {}
        past_end = False
        with self.lock:
            for aid, typed in steps:
                pager = paging(program, commarea)
                if aid == "PF8" and pager and not pager["has_next"]:
                    past_end = True  # the program repaints instead of paging
                maps_in = None if typed is None else {mp: {**held, **typed}}
                res = self.task(program, aid, commarea, maps_in)
                events = res.file_events
                if res.xctl or res.abend or not res.screens:
                    raise RegionError(f"{program} left the inquiry ({res.xctl or res.abend})")
                if any(e.cmd in WRITE_CMDS for e in events):
                    raise RegionError(f"{program} attempted a write during an inquiry")
                commarea, held = res.commarea, held_fields(res.screens[-1])
                if typed and res.screens[-1].fields.get("ERRMSGO", "").strip() in INPUT_REJECTED:
                    break
        screen = res.screens[-1]
        return {
            "fields": {k[:-1]: v for k, v in screen.fields.items() if k.endswith("O")},
            "events": events,
            "pager": paging(program, commarea),
            "past_end": past_end,
            "notfound": any(e.resp == NOTFND for e in events),
        }


def _inputs(view: dict) -> list[dict]:
    cells = [it for line in view.get("rows", []) for it in line]
    if view.get("table"):
        cells += [c for row in view["table"]["rows"] for c in row]
    return [it for it in cells if it["kind"] == "field" and it["input"]]


def blank(text: str) -> bool:
    return is_blank(text) or not text.strip()
