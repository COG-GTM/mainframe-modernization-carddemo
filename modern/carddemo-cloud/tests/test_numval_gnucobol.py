"""NUMVAL / NUMVAL-C / TEST-NUMVAL(-C) ports checked against GnuCOBOL itself."""

from __future__ import annotations

import os
import random
import shutil
import subprocess
from decimal import Decimal

import pytest

from carddemo.cobol import check_numval, numval

PROGRAM = """       IDENTIFICATION DIVISION.
       PROGRAM-ID. NUMVALT.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01 WS-IN      PIC X(15).
       01 WS-EOF     PIC X VALUE 'N'.
       01 WS-T       PIC 9(4).
       01 WS-TC      PIC 9(4).
       01 WS-V       PIC -9(18).9(8).
       01 WS-VC      PIC -9(18).9(8).
       PROCEDURE DIVISION.
           PERFORM UNTIL WS-EOF = 'Y'
              ACCEPT WS-IN
                 ON EXCEPTION MOVE 'Y' TO WS-EOF
                 NOT ON EXCEPTION
                    COMPUTE WS-T = FUNCTION TEST-NUMVAL(WS-IN)
                    COMPUTE WS-TC = FUNCTION TEST-NUMVAL-C(WS-IN)
                    COMPUTE WS-V = FUNCTION NUMVAL(WS-IN)
                    COMPUTE WS-VC = FUNCTION NUMVAL-C(WS-IN)
                    DISPLAY WS-T '|' WS-TC '|' WS-V '|' WS-VC
              END-ACCEPT
           END-PERFORM
           STOP RUN.
"""
FIXED = [
    "5000.00",
    "$7,500.25",
    "-12.34",
    "12a",
    "1,2.3.4",
    "-",
    "5 0",
    "10.00CR",
    "$-3.5",
    "99999999999.99",
    " 12 ",
    "+1",
    "1-",
    "1 -",
    "--1",
    "1DB",
    "1CR ",
    "1C",
    ".",
    ".5",
    "5.",
    "$",
    "$1",
    "1$",
    "1,000",
    ",1",
    "1..2",
    "  ",
    "1 2",
    "+ 1",
    "CR",
    "-$1",
    "$ 1",
    "1.2.",
    "0",
    "000.000",
    "1D",
    "1DBX",
    "12CRDB",
]


def corpus() -> list[str]:
    rnd = random.Random(20261218)
    alphabet = "0123456789 .,+-$CRDBx"
    return FIXED + [
        "".join(rnd.choice(alphabet) for _ in range(rnd.randint(1, 15))) for _ in range(3000)
    ]


@pytest.fixture(scope="module")
def gnucobol(tmp_path_factory):
    if not shutil.which("cobc"):
        if os.environ.get("CARDDEMO_REQUIRE_PARITY") == "1":
            pytest.fail("CARDDEMO_REQUIRE_PARITY=1 but GnuCOBOL (cobc) is not installed")
        pytest.skip("GnuCOBOL (cobc) not installed: NUMVAL parity NOT checked")
    d = tmp_path_factory.mktemp("numval")
    (d / "NUMVALT.cbl").write_text(PROGRAM)
    subprocess.run(
        ["cobc", "-x", "-o", str(d / "numvalt"), str(d / "NUMVALT.cbl")], check=True, cwd=d
    )
    return d / "numvalt"


def test_numval_matches_gnucobol(gnucobol):
    inputs = corpus()
    out = subprocess.run(
        [str(gnucobol)],
        input="\n".join(s.ljust(15) for s in inputs) + "\n",
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    assert len(out) == len(inputs)
    diffs = []
    for s, line in zip(inputs, out, strict=True):
        t, tc, v, vc = line.split("|")
        text = s.ljust(15)
        got = (
            check_numval(text),
            check_numval(text, currency=True),
            numval(text),
            numval(text, currency=True),
        )
        want = (int(t), int(tc), Decimal(v), Decimal(vc))
        if got != want:
            diffs.append((s, got, want))
    assert diffs == []
