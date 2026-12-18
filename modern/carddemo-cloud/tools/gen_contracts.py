"""Regenerate carddemo/contracts/bms_maps.json from the unmodified BMS sources.

Reads app/bms/*.bms (screen positions, attributes, literals) and app/cpy-bms/*.CPY
(symbolic-map field lengths and PICIN/PICOUT) so the modern views and the CICS map
buffers are derived from the legacy definitions rather than retyped.

    python tools/gen_contracts.py          # rewrite the JSON
    python tools/gen_contracts.py --check  # exit 1 if the JSON is stale
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parents[1] / "carddemo" / "contracts" / "bms_maps.json"


def _statements(path: Path):
    stmt, label = None, None
    for raw in path.read_text(errors="replace").splitlines():
        if raw.startswith("*") or not raw.strip():
            continue
        body, cont = raw[:71], raw[71:72].strip()
        if stmt is None:
            m = re.match(r"(\S*)\s+(\S+)\s*(.*)", body)
            if not m:
                continue
            label, stmt = m[1], [m[2], m[3].rstrip()]
        else:
            stmt[1] += body[15:].rstrip() if stmt[1].count("'") % 2 else body[15:].strip()
        if not cont:
            yield label, stmt[0], stmt[1].rstrip()
            stmt = None


def _operands(text: str) -> dict[str, str]:
    out, i, key = {}, 0, ""
    while i < len(text):
        m = re.match(r"([A-Z]+)=", text[i:])
        if not m:
            i += 1
            continue
        key, i = m[1], i + len(m[0])
        if text[i] == "'":
            j = i + 1
            val = ""
            while j < len(text):
                if text[j] == "'" and text[j + 1 : j + 2] == "'":
                    val, j = val + "'", j + 2
                elif text[j] == "'":
                    break
                else:
                    val, j = val + text[j], j + 1
            out[key], i = val, j + 1
        elif text[i] == "(":
            j = text.index(")", i)
            out[key], i = text[i + 1 : j], j + 1
        else:
            m2 = re.match(r"[^,\s]*", text[i:])
            assert m2 is not None  # the pattern matches the empty string
            out[key], i = m2[0], i + len(m2[0])
    return out


def _symbolic(path: Path) -> dict[str, dict[str, dict]]:
    maps: dict[str, dict[str, dict]] = {}
    current = None
    for raw in path.read_text(errors="replace").splitlines():
        code = raw[6:72]
        if raw[6:7] == "*":
            continue
        parts = code.strip().rstrip(".").split()
        if len(parts) < 2:
            continue
        if parts[0] == "01":
            name = parts[1]
            current = maps.setdefault(name[:-1], {})
            continue
        pic = re.search(r"PIC(?:TURE)?\s+(\S+)", code)
        name = parts[1]
        if pic and name != "FILLER" and current is not None and name[-1] in "IO":
            base = name[:-1]
            pic_s = pic[1].rstrip(".")
            entry = current.setdefault(base, {})
            entry["ipic" if name[-1] == "I" else "opic"] = pic_s
    return maps


def build() -> dict:
    result = {}
    for bms in sorted((ROOT / "app" / "bms").glob("*.bms")):
        mapset = bms.stem.upper()
        sym = _symbolic(ROOT / "app" / "cpy-bms" / f"{mapset}.CPY")
        current: Any = None
        for label, op, text in _statements(bms):
            ops = _operands(text)
            if op == "DFHMDI":
                current = {"mapset": mapset, "fields": [], "literals": []}
                result[label] = current
            elif op == "DFHMDF" and current is not None:
                row, col = (int(x) for x in ops["POS"].split(","))
                item = {
                    "row": row,
                    "col": col,
                    "length": int(ops["LENGTH"]),
                    "attrb": [a.strip() for a in ops.get("ATTRB", "").split(",") if a.strip()],
                    "color": ops.get("COLOR", ""),
                    "initial": ops.get("INITIAL", ""),
                }
                if ops.get("HILIGHT"):
                    item["hilight"] = ops["HILIGHT"]
                if label:
                    item["name"] = label
                    entry = {}
                    for m in sym.values():
                        if label in m:
                            entry = m[label]
                    for k in ("ipic", "opic"):
                        if not entry.get(k, "").startswith("X"):
                            item[k] = entry.get(k)
                    current["fields"].append(item)
                else:
                    current["literals"].append(item)
    return result


def main() -> int:
    text = json.dumps(build(), indent=1, sort_keys=True) + "\n"
    if "--check" in sys.argv:
        stale = not OUT.exists() or OUT.read_text() != text
        print("bms_maps.json is stale" if stale else "bms_maps.json is current")
        return int(stale)
    OUT.write_text(text)
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
