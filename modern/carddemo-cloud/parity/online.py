"""Run a CICS conversation through the real COBOL (GnuCOBOL + cicssim) and through the
ported program over identical datasets, then diff every observable output field by field.

Observable outputs per task: each SEND MAP (map, every O/A/C field), SEND TEXT and TD
records, XCTL target, RETURN TRANSID, ABEND code and the COMMAREA passed on. After the
conversation, every dataset is compared record by record.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import cast

from carddemo.cics import Files, Task, run_program
from carddemo.copybooks import datasets as modern_datasets
from carddemo.dates import BY_NAME
from carddemo.online import PROGRAMS
from carddemo.store import Collation, MemoryStore

sys.path.insert(0, str(Path(__file__).parent / "oracle"))

JCL_DIR = Path(__file__).resolve().parents[3] / "app" / "jcl"
# where each dataset's IDCAMS DEFINE lives: the oracle's keys come from there, not from the port
JCL_DEFINES = {
    "ACCTDAT": ("ACCTFILE", "CLUSTER"),
    "CARDDAT": ("CARDFILE", "CLUSTER"),
    "CARDAIX": ("CARDFILE", "ALTERNATEINDEX"),
    "CUSTDAT": ("CUSTFILE", "CLUSTER"),
    "CCXREF": ("XREFFILE", "CLUSTER"),
    "CXACAIX": ("XREFFILE", "ALTERNATEINDEX"),
    "TRANSACT": ("TRANFILE", "CLUSTER"),
    "USRSEC": ("DUSRSECJ", "CLUSTER"),
    "TCATBALF": ("TCATBALF", "CLUSTER"),
    "DISCGRP": ("DISCGRP", "CLUSTER"),
    "TRANTYPE": ("TRANTYPE", "CLUSTER"),
    "TRANCATG": ("TRANCATG", "CLUSTER"),
}


def jcl_key(dd: str) -> tuple[int, int]:
    """(offset, length) from the dataset's IDCAMS KEYS(length offset)."""
    jcl, kind = JCL_DEFINES[dd]
    text = (JCL_DIR / f"{jcl}.jcl").read_text()
    m = re.search(rf"DEFINE\s+{kind}\b.*?KEYS\((\d+)[ ,]+(\d+)\)", text, re.S)
    if m is None:
        raise ValueError(f"no KEYS in {jcl}.jcl {kind}")
    return int(m[2]), int(m[1])


DATE, TIME = "2024-03-15", "10:11:12"
NOW = datetime(2024, 3, 15, 10, 11, 12)
CHAIN = object()


@dataclass
class Step:
    program: str
    aid: str = "ENTER"
    fields: dict[str, str] | None = None
    map: str | None = None
    commarea: object = CHAIN
    faults: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)


@dataclass
class Outcome:
    screens: list[tuple[str, dict[str, str], str | None]]
    texts: list[str]
    xctl: str | None
    transid: str | None
    abend: str | None
    commarea: str | None


@dataclass
class _Shape:
    rec_len: int
    key_len: int


def load_modern(files: dict[str, list[str]]) -> Files:
    store = MemoryStore(Collation.ASCII)
    dss = modern_datasets()
    for name, recs in files.items():
        ds = dss[name]
        if ds.key_off or not ds.unique:
            continue  # an alternate index is a view over its base collection
        for raw in recs:
            store.insert(
                ds.collection,
                raw[ds.key_off : ds.key_off + ds.key_len],
                ds.to_doc(ds.layout.wrap(raw)),
            )
    return Files(store, dss)


def modern_records(files: Files, name: str) -> list[str]:
    ds = files.datasets[name]
    return [ds.from_doc(doc) for _, doc in files.store.scan(ds.collection)]


def _oracle_outcome(res) -> Outcome:
    return Outcome(
        [(s.map, dict(s.fields), s.cursor) for s in res.screens],
        list(res.texts),
        res.xctl,
        res.return_transid,
        res.abend,
        res.commarea.decode("latin-1") if res.commarea is not None else None,
    )


def _modern_outcome(res) -> Outcome:
    screens = [(s.map, dict(s.fields), s.cursor) for s in res.screens]
    return Outcome(
        screens,
        res.texts + [f"TD:{q.strip()}:{d}" for q, d in res.td],
        res.xctl,
        res.return_transid,
        res.abend,
        res.commarea,
    )


def _diff_outcome(i: int, o: Outcome, m: Outcome) -> list[str]:
    diffs = []
    for attr in ("xctl", "transid", "abend", "commarea"):
        a, b = getattr(o, attr), getattr(m, attr)
        if (a or None) != (b or None):
            diffs.append(f"step {i}: {attr}: cobol={a!r} modern={b!r}")
    if [t.rstrip() for t in o.texts] != [t.rstrip() for t in m.texts]:
        diffs.append(f"step {i}: texts: cobol={o.texts!r} modern={m.texts!r}")
    if len(o.screens) != len(m.screens):
        diffs.append(f"step {i}: screens sent: cobol={len(o.screens)} modern={len(m.screens)}")
    for j, ((om, of, oc), (mm, mf, mc)) in enumerate(zip(o.screens, m.screens, strict=False)):
        if om != mm:
            diffs.append(f"step {i}: screen {j}: map cobol={om} modern={mm}")
            continue
        if oc != mc:
            diffs.append(f"step {i}: screen {j} {om} cursor: cobol={oc} modern={mc}")
        for name in sorted(set(of) | set(mf)):
            if of.get(name, "") != mf.get(name, ""):
                diffs.append(
                    f"step {i}: screen {j} {om}.{name}: "
                    f"cobol={of.get(name, '')!r} modern={mf.get(name, '')!r}"
                )
    return diffs


class Conversation:
    """One region per side, loaded with the same raw fixed-width records."""

    def __init__(self, cobol, workdir: Path, files: dict[str, list[str]]):
        from harness.cics import Cics

        self.cobol = cobol
        self.oracle = Cics(cobol, workdir)
        self.names = list(files)
        dss = modern_datasets()
        for name, recs in files.items():
            key = jcl_key(name)
            self.oracle.dataset(name, _Shape(dss[name].layout.length, key[1]), recs, key=key)
        self.modern = load_modern(files)
        self.ca_o: str | None = None
        self.ca_m: str | None = None
        self.outcomes: list[tuple[Outcome, Outcome]] = []

    def step(self, s: Step) -> list[str]:
        ca_o = self.ca_o if s.commarea is CHAIN else s.commarea
        ca_m = cast("str | None", self.ca_m if s.commarea is CHAIN else s.commarea)
        maps_o, maps_m = None, None
        if s.fields is not None:
            mp = s.map or _default_map(s.program)
            maps_o = {mp: self.cobol.bms_maps()[mp].build_input(**s.fields)}
            maps_m = {mp: {k.upper(): str(v) for k, v in s.fields.items()}}
        r_o = self.oracle.run(s.program, s.aid, ca_o, maps_o, s.faults, DATE, TIME, env=s.env)
        stub = BY_NAME.get(s.env.get("CEEDAYS_RESULT", "VALID"), (4, 2522))
        # each task gets fresh file state (no browse, update lock or journal), as in Region.task
        self.modern = Files(self.modern.store, self.modern.datasets, list(s.faults))
        r_m = run_program(
            PROGRAMS[s.program],
            Task(s.program, self.modern, s.aid, ca_m, maps_m, NOW, ceedays=lambda d, f: stub),
        )
        o, m = _oracle_outcome(r_o), _modern_outcome(r_m)
        self.ca_o, self.ca_m = o.commarea, m.commarea
        self.outcomes.append((o, m))
        return _diff_outcome(len(self.outcomes), o, m)

    def files_diff(self) -> list[str]:
        diffs = []
        dss = modern_datasets()
        for name in self.names:
            if dss[name].key_off or not dss[name].unique:
                continue
            ro = self.oracle.records(name)
            rm = modern_records(self.modern, name)
            if ro != rm:
                so, sm = set(ro), set(rm)
                diffs.append(
                    f"{name}: cobol-only={sorted(so - sm)!r} modern-only={sorted(sm - so)!r}"
                )
        return diffs


def _default_map(program: str) -> str:
    from carddemo.online import MAP_OF

    return MAP_OF[program]
