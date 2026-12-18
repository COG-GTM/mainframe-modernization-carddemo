"""Regenerate carddemo/contracts/lookups.json from the unmodified app/cpy/CSLKPCDY.cpy.

The copybook's 88-level VALUES lists (phone area codes, US state codes, state + first two
ZIP digits) become JSON arrays keyed by the condition name, in copybook order.

    python tools/gen_lookups.py          # rewrite the JSON
    python tools/gen_lookups.py --check  # exit 1 if the JSON is stale
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "app" / "cpy" / "CSLKPCDY.cpy"
OUT = Path(__file__).resolve().parents[1] / "carddemo" / "contracts" / "lookups.json"


def build() -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    current = None
    for raw in SOURCE.read_text().splitlines():
        if len(raw) > 6 and raw[6] == "*":
            continue
        code = raw[7:72]
        m = re.search(r"\b88\s+(\S+)", code)
        if m:
            current = result.setdefault(m.group(1), [])
            code = code[m.end() :]
        if current is None:
            continue
        current.extend(re.findall(r"'([^']*)'", code))
        if code.rstrip().endswith("."):
            current = None
    return result


def main() -> int:
    text = json.dumps(build(), indent=1) + "\n"
    if "--check" in sys.argv:
        stale = not OUT.exists() or OUT.read_text() != text
        print("lookups.json is stale" if stale else "lookups.json is current")
        return int(stale)
    OUT.write_text(text)
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
