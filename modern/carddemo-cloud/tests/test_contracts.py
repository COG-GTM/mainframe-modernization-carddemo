# Synthetic data: no PHI
"""The layouts in carddemo/copybooks.py are transcriptions: re-parse the unmodified
copybooks and fail on any drift in field order, name, picture class, length or scale."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from carddemo import copybooks as C
from carddemo.cobol import Layout

CPY = Path(__file__).resolve().parents[3] / "app" / "cpy"
TRANSCRIBED = {
    "CVACT01Y": C.ACCOUNT,
    "CVACT02Y": C.CARD,
    "CVACT03Y": C.XREF,
    "CVCUS01Y": C.CUSTOMER,
    "CVTRA01Y": C.TCATBAL,
    "CVTRA02Y": C.DISCGRP,
    "CVTRA03Y": C.TRANTYPE,
    "CVTRA04Y": C.TRANCATG,
    "CVTRA05Y": C.TRAN,
    "CVTRA06Y": C.DALYTRAN,
    "CSUSR01Y": C.USRSEC,
    "COCOM01Y": C.COMMAREA,
}


def copybook_items(name: str) -> list[tuple[str, str, int, int]]:
    """Elementary items (name, class, digits/characters, scale) in source order."""
    text = " ".join(
        line[6:72]
        for line in (CPY / f"{name}.cpy").read_text().splitlines()
        if len(line) > 6 and line[6] not in "*/"
    )
    items = []
    for stmt in text.split("."):
        m = re.match(r"\s*(\d\d)\s+([A-Z0-9-]+)(.*)", stmt)
        if not m or m[1] == "88":
            continue
        pic = re.search(r"\bPIC(?:TURE)?\s+(\S+)", m[3])
        if not pic or "REDEFINES" in m[3]:
            continue
        expanded = re.sub(r"(.)\((\d+)\)", lambda g: g[1] * int(g[2]), pic[1])
        kind = "X" if "X" in expanded else ("S9" if expanded.startswith("S") else "9")
        length = len(expanded.replace("S", "").replace("V", ""))
        scale = len(expanded.split("V")[1]) if "V" in expanded else 0
        items.append((m[2], kind, length, scale))
    return items


def layout_items(layout: Layout) -> list[tuple[str, str, int, int]]:
    out = []
    for name in layout.order:
        f = layout.items[name][1]
        if not f.children and not f.redefines and f.name != "FILLER":
            out.append((f.name, f.kind, f.length, f.scale))
    return out


@pytest.mark.parametrize("copybook", sorted(TRANSCRIBED))
def test_layout_matches_unmodified_copybook(copybook):
    """Named items match one for one; FILLERs are checked through the record length."""
    layout, items = TRANSCRIBED[copybook], copybook_items(copybook)
    assert layout_items(layout) == [i for i in items if i[0] != "FILLER"]
    assert layout.length == sum(i[2] for i in items)
