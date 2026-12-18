"""A CICS-shaped runtime for the ported online programs.

Programs are pseudo-conversational: one ``Task`` per user interaction, a COMMAREA
carried between tasks, BMS map buffers for screen I/O, and file control over the
document store. Command semantics (RESP codes, browse positioning, DUPKEY on
duplicate alternate keys, REWRITE needing READ UPDATE) follow CICS file control.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from .cobol import HIGH, LOW, Layout, Rec, edit
from .store import DocumentStore, DuplicateKey, NotFound

NORMAL, ERROR, NOTFND, DUPREC, DUPKEY, INVREQ, IOERR = 0, 1, 13, 14, 15, 16, 17
NOSPACE, NOTOPEN, ENDFILE, LENGERR, MAPFAIL, FILENOTFOUND = 18, 19, 20, 22, 36, 12
RESP_NAMES = {
    "NORMAL": NORMAL,
    "ERROR": ERROR,
    "FILENOTFOUND": FILENOTFOUND,
    "NOTFND": NOTFND,
    "DUPREC": DUPREC,
    "DUPKEY": DUPKEY,
    "INVREQ": INVREQ,
    "IOERR": IOERR,
    "NOSPACE": NOSPACE,
    "NOTOPEN": NOTOPEN,
    "ENDFILE": ENDFILE,
    "LENGERR": LENGERR,
    "MAPFAIL": MAPFAIL,
}

AIDS = ["ENTER", "CLEAR", "PA1", "PA2", "PA3"] + [f"PF{i}" for i in range(1, 25)]

# DFHBMSCA attribute/colour bytes (IBM-defined EBCDIC code points, as in DFHBMSCA).
DFHBMPRF, DFHBMFSE, DFHBMPRO, DFHBMASK, DFHBMDAR, DFHBMBRY = (
    "\x61",
    "\xc1",
    "\x60",
    "\xf0",
    "\x4c",
    "\xc8",
)
DFHBMUNP, DFHBMUNN, DFHBMASB = "\x40", "\x50", "\xf8"
DFHDFCOL, DFHBLUE, DFHRED, DFHPINK, DFHGREEN, DFHTURQ, DFHYELLO, DFHNEUTR = (
    "\x00",
    "\xf1",
    "\xf2",
    "\xf3",
    "\xf4",
    "\xf5",
    "\xf6",
    "\xf7",
)
COLOR_NAMES = {
    DFHBLUE: "blue",
    DFHRED: "red",
    DFHPINK: "pink",
    DFHGREEN: "green",
    DFHTURQ: "turquoise",
    DFHYELLO: "yellow",
    DFHNEUTR: "neutral",
}

MAPS: dict = json.loads((Path(__file__).parent / "contracts" / "bms_maps.json").read_text())


class TaskEnd(Exception):
    """EXEC CICS RETURN / XCTL / ABEND: the program gives up control."""


@dataclass
class Screen:
    map: str
    mapset: str
    flags: list[str]
    fields: dict[str, str]
    cursor: str | None = None

    def __getitem__(self, name: str) -> str:
        return self.fields[name.upper()]


class MapBuf:
    """Symbolic map storage shared by the input (``I``) and output (``O``) views."""

    def __init__(self, name: str):
        self.name = name
        self.defs = {f["name"]: f for f in MAPS[name]["fields"]}
        self.low()

    def low(self) -> None:
        """MOVE LOW-VALUES TO <map>O (also clears the attribute/colour bytes)."""
        self.val = {n: LOW * f["length"] for n, f in self.defs.items()}
        self.attr = {n: LOW for n in self.defs}
        self.color = {n: LOW for n in self.defs}
        self.cursor = {n: 0 for n in self.defs}

    def __getitem__(self, name: str) -> str:
        return self.val[name]

    def __setitem__(self, name: str, value) -> None:
        f = self.defs[name]
        if isinstance(value, (int, Decimal)) and not isinstance(value, bool):
            value = edit(Decimal(value), f["opic"]) if f.get("opic") else str(value)
        if value in (LOW, HIGH):
            value = value * f["length"]
        self.val[name] = str(value).ljust(f["length"])[: f["length"]]

    def receive(self, values: dict[str, str]) -> None:
        """RECEIVE MAP: modified fields arrive space padded with their length set."""
        self.low()
        for name, v in values.items():
            n = self.defs[name]["length"]
            self.val[name] = v.ljust(n)[:n]
            self.cursor[name] = len(v.rstrip())

    def output(self) -> dict[str, str]:
        out = {}
        for n in self.defs:
            for suffix, v in (("O", self.val[n]), ("A", self.attr[n]), ("C", self.color[n])):
                out[n + suffix] = v.replace(LOW, " ").rstrip()
        return out


@dataclass
class Dataset:
    """A CICS file: a store collection viewed through a record layout and key."""

    collection: str
    layout: Layout
    key_off: int
    key_len: int
    unique: bool
    to_doc: Callable[[Rec], dict]
    from_doc: Callable[[dict], str]


@dataclass
class FileEvent:
    cmd: str
    dataset: str
    resp: int


class Files:
    """EXEC CICS file control over the document store."""

    def __init__(
        self, store: DocumentStore, datasets: dict[str, Dataset], faults: list[str] | None = None
    ):
        self.store = store
        self.datasets = datasets
        self.faults = [f.split() for f in faults or []]
        self.events: list[FileEvent] = []
        self._browse: dict[str, dict] = {}
        self._update: dict[str, str] = {}
        self._journal: list[tuple[str, str, dict | None]] = []

    # -- records ordered by the dataset key (alternate indexes may repeat keys)
    def _records(self, ds: Dataset) -> list[tuple[str, str]]:
        rows = []
        for _, doc in self.store.scan(ds.collection):
            raw = ds.from_doc(doc)
            rows.append((raw[ds.key_off : ds.key_off + ds.key_len], raw))
        if not ds.unique or ds.key_off:
            rows.sort(key=lambda r: self.store.collation.sort_key(r[0]))
        return rows

    def _key(self, ds: Dataset, key: str) -> str:
        return key[: ds.key_len].ljust(ds.key_len)

    def _fault(self, cmd: str, name: str) -> int | None:
        for f in self.faults:
            if f[0] in ("*", cmd) and f[1] in ("*", name):
                return RESP_NAMES.get(f[2], None) if not f[2].isdigit() else int(f[2])
        return None

    def _lower_bound(self, rows, key: str) -> int:
        sk = self.store.collation.sort_key
        target = sk(key)
        lo, hi = 0, len(rows)
        while lo < hi:
            mid = (lo + hi) // 2
            if sk(rows[mid][0]) < target:
                lo = mid + 1
            else:
                hi = mid
        return lo

    def _done(self, cmd: str, name: str, resp: int) -> int:
        self.events.append(FileEvent(cmd, name, resp))
        return resp

    def read(self, name: str, key: str, update: bool = False) -> tuple[int, str | None]:
        forced = self._fault("READ", name)
        if forced is not None:
            return self._done("READ", name, forced), None
        ds = self.datasets[name]
        key = self._key(ds, key)
        if ds.unique and ds.key_off == 0:
            doc = self.store.get(ds.collection, key)
            if doc is None:
                return self._done("READ", name, NOTFND), None
            resp, raw = NORMAL, ds.from_doc(doc)
        else:
            rows = self._records(ds)
            i = self._lower_bound(rows, key)
            if i >= len(rows) or rows[i][0] != key:
                return self._done("READ", name, NOTFND), None
            raw = rows[i][1]
            resp = DUPKEY if i + 1 < len(rows) and rows[i + 1][0] == key else NORMAL
        if update:
            self._update[name] = key
        return self._done("READ", name, resp), raw

    def write(self, name: str, raw: str) -> int:
        forced = self._fault("WRITE", name)
        if forced is not None:
            return self._done("WRITE", name, forced)
        ds = self.datasets[name]
        key = self._key(ds, raw[ds.key_off :])
        try:
            self.store.insert(ds.collection, key, ds.to_doc(ds.layout.wrap(raw)))
        except DuplicateKey:
            return self._done("WRITE", name, DUPREC)
        self._journal.append((ds.collection, key, None))
        return self._done("WRITE", name, NORMAL)

    def rewrite(self, name: str, raw: str) -> int:
        forced = self._fault("REWRITE", name)
        if forced is not None:
            return self._done("REWRITE", name, forced)
        ds = self.datasets[name]
        if name not in self._update:
            return self._done("REWRITE", name, INVREQ)
        key = self._key(ds, raw[ds.key_off :])
        prior = self.store.get(ds.collection, key)
        try:
            self.store.replace(ds.collection, key, ds.to_doc(ds.layout.wrap(raw)))
        except NotFound:
            return self._done("REWRITE", name, NOTFND)
        self._journal.append((ds.collection, key, prior))
        del self._update[name]
        return self._done("REWRITE", name, NORMAL)

    def delete(self, name: str, key: str | None = None) -> int:
        forced = self._fault("DELETE", name)
        if forced is not None:
            return self._done("DELETE", name, forced)
        ds = self.datasets[name]
        if key is None:
            if name not in self._update:
                return self._done("DELETE", name, INVREQ)
            key = self._update[name]
        key = self._key(ds, key)
        prior = self.store.get(ds.collection, key)
        try:
            self.store.delete(ds.collection, key)
        except NotFound:
            return self._done("DELETE", name, NOTFND)
        self._journal.append((ds.collection, key, prior))
        self._update.pop(name, None)
        return self._done("DELETE", name, NORMAL)

    def startbr(self, name: str, key: str, equal: bool = False) -> int:
        forced = self._fault("STARTBR", name)
        if forced is not None:
            return self._done("STARTBR", name, forced)
        ds = self.datasets[name]
        key = self._key(ds, key)
        rows = self._records(ds)
        pos = self._lower_bound(rows, key)
        self._browse[name] = {"pos": pos, "last": None, "key": key}
        if equal and (pos >= len(rows) or rows[pos][0] != key):
            return self._done("STARTBR", name, NOTFND)
        if pos >= len(rows) and key != HIGH * ds.key_len:
            return self._done("STARTBR", name, NOTFND)
        return self._done("STARTBR", name, NORMAL)

    def _readbr(self, cmd: str, name: str) -> tuple[int, str | None]:
        forced = self._fault(cmd, name)
        if forced is not None:
            return self._done(cmd, name, forced), None
        br = self._browse.get(name)
        if br is None:
            return self._done(cmd, name, INVREQ), None
        ds = self.datasets[name]
        rows = self._records(ds)
        # Re-anchor on the last key read so concurrent inserts do not shift the cursor.
        if br["last"] is None:
            i = br["pos"] if cmd == "READNEXT" else min(br["pos"], len(rows) - 1)
        else:
            j = self._lower_bound(rows, br["last_key"])
            if cmd == "READNEXT":
                i = j + (1 if j < len(rows) and rows[j][0] == br["last_key"] else 0) + br["dup"]
            else:
                i = j - 1 + br["dup"]
        if i < 0 or i >= len(rows):
            return self._done(cmd, name, ENDFILE), None
        key, raw = rows[i]
        first = self._lower_bound(rows, key)
        br.update(last=i, last_key=key, dup=i - first)
        resp = DUPKEY if i + 1 < len(rows) and rows[i + 1][0] == key else NORMAL
        return self._done(cmd, name, resp), raw

    def readnext(self, name: str) -> tuple[int, str | None]:
        return self._readbr("READNEXT", name)

    def readprev(self, name: str) -> tuple[int, str | None]:
        return self._readbr("READPREV", name)

    def endbr(self, name: str) -> None:
        self._browse.pop(name, None)
        self._done("ENDBR", name, NORMAL)


@dataclass
class TaskResult:
    program: str
    screens: list[Screen] = field(default_factory=list)
    texts: list[str] = field(default_factory=list)
    td: list[tuple[str, str]] = field(default_factory=list)
    xctl: str | None = None
    return_transid: str | None = None
    returned: bool = False
    abend: str | None = None
    commarea: str | None = None
    file_events: list[FileEvent] = field(default_factory=list)

    @property
    def screen(self) -> Screen:
        return self.screens[-1]


class Task:
    """EIB + command surface for one program invocation."""

    def __init__(
        self,
        program: str,
        files: Files,
        aid: str = "ENTER",
        commarea: str | None = None,
        maps_in: dict[str, dict[str, str]] | None = None,
        now: datetime | None = None,
        td_faults: list[str] | None = None,
        applid: str = "CARDDEMO",
        sysid: str = "CICS",
        ceedays: Callable[[str, str], tuple[int, int]] | None = None,
    ):
        from .dates import ceedays as real_ceedays

        self.ceedays = ceedays or real_ceedays
        self.program = program
        self.applid, self.sysid = applid, sysid
        self.files = files
        self.eibaid = aid
        self.commarea_in = commarea or ""
        self.eibcalen = len(commarea) if commarea else 0
        self.maps_in = maps_in or {}
        self.now = now or datetime.now()
        self.td_faults = td_faults or []
        self.result = TaskResult(program)

    def dfhcommarea(self, layout: Layout) -> Rec:
        """MOVE DFHCOMMAREA(1:EIBCALEN) TO <working-storage commarea>."""
        rec = layout.wrap()
        if self.eibcalen:
            rec.raw = self.commarea_in[: layout.length].ljust(layout.length)
        return rec

    def receive(self, buf: MapBuf) -> int:
        values = self.maps_in.get(buf.name)
        if values is None:
            return MAPFAIL
        buf.receive(values)
        return NORMAL

    def send_map(self, buf: MapBuf, flags: tuple[str, ...] = ("ERASE", "CURSOR")) -> None:
        cur = next((n for n, c in buf.cursor.items() if c == -1), None)
        self.result.screens.append(
            Screen(buf.name, MAPS[buf.name]["mapset"], list(flags), buf.output(), cur)
        )

    def send_text(self, text: str) -> None:
        self.result.texts.append(text)

    def writeq_td(self, queue: str, data: str) -> int:
        if queue in self.td_faults:
            return IOERR
        forced = self.files._fault("WRITEQ", queue)
        if forced:
            return forced
        self.result.td.append((queue, data))
        return NORMAL

    def xctl(self, program: str, commarea: str | None = None) -> None:
        self.result.xctl = program.strip()
        self.result.commarea = commarea
        raise TaskEnd

    def return_(self, transid: str | None = None, commarea: str | None = None) -> None:
        self.result.returned = True
        self.result.return_transid = transid
        self.result.commarea = commarea
        raise TaskEnd

    def syncpoint(self, rollback: bool = False) -> None:
        """EXEC CICS SYNCPOINT [ROLLBACK]: commit, or undo every file change since the last
        syncpoint (the unit of work starts with the task)."""
        journal, self.files._journal = self.files._journal, []
        if not rollback:
            return
        store = self.files.store
        for collection, key, prior in reversed(journal):
            if store.get(collection, key) is not None:
                store.delete(collection, key)
            if prior is not None:
                store.insert(collection, key, prior)

    def abend(self, code: str) -> None:
        self.result.abend = code
        raise TaskEnd

    def header(self, buf: MapBuf, tranid: str, pgm: str) -> None:
        """POPULATE-HEADER-INFO: titles, tran/program names and MM/DD/YY HH:MM:SS."""
        buf["TITLE01"] = "        Mainframe Modernization        "
        buf["TITLE02"] = "              CardDemo                  "
        buf["TRNNAME"] = tranid
        buf["PGMNAME"] = pgm
        buf["CURDATE"] = self.now.strftime("%m/%d/%y")
        buf["CURTIME"] = self.now.strftime("%H:%M:%S")


ProgramFn = Callable[[Task], None]


def run_program(fn: ProgramFn, task: Task) -> TaskResult:
    try:
        fn(task)
    except TaskEnd:
        pass
    except Exception:
        task.syncpoint(rollback=True)  # an abending task's unit of work is backed out
        raise
    task.result.file_events = list(task.files.events)
    return task.result
