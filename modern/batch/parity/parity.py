#!/usr/bin/env python3
"""Byte-for-byte parity check: original COBOL (GnuCOBOL) vs the Java ports.

Compiles CBTRN02C, CBACT04C and CBTRN03C from app/cbl with GnuCOBOL (BDB indexed files), runs them
and the Java jar on the same app/data/ASCII inputs with a pinned clock, and diffs every output file
and return code. Scenarios chain like the nightly cycle: POSTTRAN -> INTCALC -> TRANREPT.

Usage: python3 parity/parity.py [--update-golden]   (from modern/batch; needs cobc, java 17, mvn)

--update-golden refreshes src/test/resources/golden from the COBOL outputs, for GoldenParityTest.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

BATCH = Path(__file__).resolve().parent.parent
REPO = BATCH.parent.parent
CBL = REPO / "app" / "cbl"
CPY = REPO / "app" / "cpy"
DATA = REPO / "app" / "data" / "ASCII"
WORK = BATCH / "parity" / "work"
JAR = BATCH / "target" / "carddemo-batch.jar"
GOLDEN = BATCH / "src" / "test" / "resources" / "golden"

PINNED_JAVA = "2022-07-18T10:30:00"
PINNED_COBOL = "2022/07/18 10:30:00"
INTCALC_PARM = "2022071800"
REPORT_RANGE = ("2022-07-01", "2022-07-31")

# name: (record length, (key offset, key length), alternate key or None)
KSDS = {
    "acct": (300, (0, 11), None),
    "xref": (50, (0, 16), None),
    "xref_aix": (50, (0, 16), (25, 11)),
    "tcatbal": (50, (0, 17), None),
    "discgrp": (50, (0, 16), None),
    "trantype": (60, (0, 2), None),
    "trancatg": (60, (0, 6), None),
    "transact": (350, (0, 16), None),
}

CEE3ABD = """\
       IDENTIFICATION DIVISION.
       PROGRAM-ID. CEE3ABD.
       PROCEDURE DIVISION.
           STOP RUN RETURNING 12.
"""

INTCALC_DRIVER = """\
       IDENTIFICATION DIVISION.
       PROGRAM-ID. INTCALL.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  EXTERNAL-PARMS.
           05  PARM-LENGTH         PIC S9(04) COMP.
           05  PARM-DATE           PIC X(10).
       PROCEDURE DIVISION.
           ACCEPT PARM-DATE FROM COMMAND-LINE
           MOVE 10 TO PARM-LENGTH
           CALL 'CBACT04C' USING EXTERNAL-PARMS
           STOP RUN.
"""


def ksds_program(name, mode):
    """COBOL that loads a line-sequential file into a KSDS, or unloads a KSDS to fixed records."""
    length, (koff, klen), alt = KSDS[name]
    fields = [(koff, klen, "KS-KEY")] + ([(alt[0], alt[1], "KS-ALT")] if alt else [])
    layout, pos = [], 0
    for off, ln, fname in sorted(fields):
        if off > pos:
            layout.append(f"           05 FILLER PIC X({off - pos}).")
        layout.append(f"           05 {fname} PIC X({ln}).")
        pos = off + ln
    if pos < length:
        layout.append(f"           05 FILLER PIC X({length - pos}).")
    alt_clause = "               ALTERNATE RECORD KEY IS KS-ALT\n" if alt else ""
    seq_org = "LINE SEQUENTIAL" if mode == "load" else "SEQUENTIAL"
    if mode == "load":
        body = """\
           OPEN INPUT SEQ-FILE OUTPUT KS-FILE
           PERFORM UNTIL EOF = 'Y'
              READ SEQ-FILE AT END MOVE 'Y' TO EOF
                NOT AT END
                  WRITE KS-REC FROM SEQ-REC
                  IF KS-STAT NOT = '00'
                     DISPLAY 'LOAD FAILED ' KS-STAT
                     STOP RUN RETURNING 8
                  END-IF
              END-READ
           END-PERFORM"""
    else:
        body = """\
           OPEN INPUT KS-FILE OUTPUT SEQ-FILE
           PERFORM UNTIL EOF = 'Y'
              READ KS-FILE NEXT AT END MOVE 'Y' TO EOF
                NOT AT END WRITE SEQ-REC FROM KS-REC
              END-READ
           END-PERFORM"""
    return f"""\
       IDENTIFICATION DIVISION.
       PROGRAM-ID. KSUTIL.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT SEQ-FILE ASSIGN TO SEQFILE
               ORGANIZATION IS {seq_org}.
           SELECT KS-FILE ASSIGN TO KSFILE
               ORGANIZATION IS INDEXED
               ACCESS MODE IS DYNAMIC
               RECORD KEY IS KS-KEY
{alt_clause}               FILE STATUS IS KS-STAT.
       DATA DIVISION.
       FILE SECTION.
       FD  SEQ-FILE.
       01  SEQ-REC PIC X({length}).
       FD  KS-FILE.
       01  KS-REC.
{chr(10).join(layout)}
       WORKING-STORAGE SECTION.
       01  KS-STAT PIC XX.
       01  EOF     PIC X VALUE 'N'.
       PROCEDURE DIVISION.
{body}
           CLOSE SEQ-FILE KS-FILE
           STOP RUN.
"""


def run(cmd, env=None, cwd=None, check=True):
    proc = subprocess.run(cmd, env=env, cwd=cwd, capture_output=True, text=True, errors="replace")
    if check and proc.returncode != 0:
        sys.exit(f"FAILED ({proc.returncode}): {' '.join(map(str, cmd))}\n{proc.stdout}\n{proc.stderr}")
    return proc


def cobc(target, *sources):
    run(["cobc", "-x", "-fsign=EBCDIC", "-I", str(CPY), "-o", str(target), *map(str, sources)])


def build():
    bin_dir = WORK / "bin"
    src_dir = WORK / "src"
    bin_dir.mkdir(parents=True)
    src_dir.mkdir()
    (src_dir / "CEE3ABD.cbl").write_text(CEE3ABD)
    (src_dir / "INTCALL.cbl").write_text(INTCALC_DRIVER)
    cobc(bin_dir / "CBTRN02C", CBL / "CBTRN02C.cbl", src_dir / "CEE3ABD.cbl")
    cobc(bin_dir / "CBTRN03C", CBL / "CBTRN03C.cbl", src_dir / "CEE3ABD.cbl")
    cobc(bin_dir / "CBACT04C", src_dir / "INTCALL.cbl", CBL / "CBACT04C.cbl", src_dir / "CEE3ABD.cbl")
    for name in KSDS:
        for mode in ("load", "unload"):
            src = src_dir / f"{mode}_{name}.cbl"
            src.write_text(ksds_program(name, mode))
            cobc(bin_dir / f"{mode}_{name}", src)
    run(["mvn", "-q", "package", "-DskipTests"], cwd=BATCH)


def cobol_env(dds):
    env = dict(os.environ, COB_CURRENT_DATE=PINNED_COBOL)
    env.update({f"DD_{dd}": str(path) for dd, path in dds.items()})
    return env


def load(name, text_file, ksds_file):
    run([WORK / "bin" / f"load_{name}"], env=cobol_env({"SEQFILE": text_file, "KSFILE": ksds_file}))


def unload(name, ksds_file, text_file):
    fixed = text_file.with_suffix(".fixed")
    run([WORK / "bin" / f"unload_{name}"], env=cobol_env({"SEQFILE": fixed, "KSFILE": ksds_file}))
    fixed_to_lines(fixed, text_file, KSDS[name][0])


def lines_to_fixed(text_file, fixed_file, length):
    with open(text_file, encoding="latin-1") as f:
        records = [line.rstrip("\r\n").ljust(length)[:length] for line in f if line.strip()]
    Path(fixed_file).write_bytes("".join(records).encode("latin-1"))


def fixed_to_lines(fixed_file, text_file, length):
    data = Path(fixed_file).read_bytes().decode("latin-1") if Path(fixed_file).exists() else ""
    records = [data[i:i + length] for i in range(0, len(data), length)]
    Path(text_file).write_text("".join(r + "\n" for r in records), encoding="latin-1")


def java(program, dds, parm=None):
    args = ["java", "-jar", str(JAR), program] + [f"{dd}={path}" for dd, path in dds.items()]
    if parm:
        args.append(f"PARM={parm}")
    return run(args, env=dict(os.environ, CARDDEMO_CURRENT_TIMESTAMP=PINNED_JAVA), check=False)


def sort_step(transact_files, out_file, date_range):
    """The SORT step of TRANREPT: INCLUDE proc date in range, SORT FIELDS=(TRAN-CARD-NUM,A)."""
    records = []
    for path in transact_files:
        with open(path, encoding="latin-1") as f:
            records += [line.rstrip("\n") for line in f if line.strip()]
    if date_range:
        records = [r for r in records if date_range[0] <= r[304:314] <= date_range[1]]
    records.sort(key=lambda r: r[262:278])
    Path(out_file).write_text("".join(r + "\n" for r in records), encoding="latin-1")


def masked(data, columns):
    """Blanks the given 0-based columns of every record."""
    if not columns:
        return data
    out = []
    for record in data.split(b"\n"):
        chars = bytearray(record)
        for col in columns:
            if col < len(chars):
                chars[col] = ord("#")
        out.append(bytes(chars))
    return b"\n".join(out)


# GnuCOBOL's COB_CURRENT_DATE pins the clock to the second; hundredths still come from the real clock,
# so the hundredths digits of TRAN-ORIG-TS / TRAN-PROC-TS written at run time are not compared.
ORIG_TS_HUNDREDTHS = (278 + 20, 278 + 21)
PROC_TS_HUNDREDTHS = (304 + 20, 304 + 21)


class Scenario:
    def __init__(self, name):
        self.name = name
        self.cob = WORK / name / "cobol"
        self.jav = WORK / name / "java"
        self.cob.mkdir(parents=True)
        self.jav.mkdir(parents=True)
        self.failures = []

    def compare(self, label, cobol_file, java_file, mask=()):
        a = masked(Path(cobol_file).read_bytes(), mask)
        b = masked(Path(java_file).read_bytes(), mask)
        records = a.count(b"\n")
        if a == b:
            note = " (timestamp hundredths masked)" if mask else ""
            print(f"  PASS {label:<28} {records:>4} records identical{note}")
            return
        self.failures.append(label)
        print(f"  FAIL {label:<28} differs")
        for i, (x, y) in enumerate(zip(a.splitlines(), b.splitlines())):
            if x != y:
                print(f"       first difference at record {i + 1}:\n       cobol: {x!r}\n       java : {y!r}")
                break
        else:
            java_records = b.count(b"\n")
            print(f"       record counts differ: cobol {records}, java {java_records}")

    def compare_rc(self, cobol_rc, java_rc):
        status = "PASS" if cobol_rc == java_rc else "FAIL"
        if cobol_rc != java_rc:
            self.failures.append("return code")
        print(f"  {status} {'return code':<28} cobol {cobol_rc}, java {java_rc}")


def posttran():
    s = Scenario("posttran")
    print("POSTTRAN / CBTRN02C")
    for f in ("acctdata.txt", "tcatbal.txt"):
        shutil.copy(DATA / f, s.jav / f)
    load("xref", DATA / "cardxref.txt", s.cob / "xref.ksds")
    load("acct", DATA / "acctdata.txt", s.cob / "acct.ksds")
    load("tcatbal", DATA / "tcatbal.txt", s.cob / "tcatbal.ksds")
    lines_to_fixed(DATA / "dailytran.txt", s.cob / "dalytran.fixed", 350)
    cob = run([WORK / "bin" / "CBTRN02C"], check=False, env=cobol_env({
        "DALYTRAN": s.cob / "dalytran.fixed", "TRANFILE": s.cob / "transact.ksds",
        "XREFFILE": s.cob / "xref.ksds", "DALYREJS": s.cob / "dalyrejs.fixed",
        "ACCTFILE": s.cob / "acct.ksds", "TCATBALF": s.cob / "tcatbal.ksds"}))
    unload("transact", s.cob / "transact.ksds", s.cob / "transact.txt")
    unload("acct", s.cob / "acct.ksds", s.cob / "acctdata.txt")
    unload("tcatbal", s.cob / "tcatbal.ksds", s.cob / "tcatbal.txt")
    fixed_to_lines(s.cob / "dalyrejs.fixed", s.cob / "dalyrejs.txt", 430)
    jav = java("CBTRN02C", {
        "DALYTRAN": DATA / "dailytran.txt", "TRANFILE": s.jav / "transact.txt",
        "XREFFILE": DATA / "cardxref.txt", "DALYREJS": s.jav / "dalyrejs.txt",
        "ACCTFILE": s.jav / "acctdata.txt", "TCATBALF": s.jav / "tcatbal.txt"})
    s.compare_rc(cob.returncode, jav.returncode)
    s.compare("transact.txt", s.cob / "transact.txt", s.jav / "transact.txt", PROC_TS_HUNDREDTHS)
    for f in ("dalyrejs.txt", "acctdata.txt", "tcatbal.txt"):
        s.compare(f, s.cob / f, s.jav / f)
    print("  java sysout: " + " | ".join(l for l in jav.stdout.splitlines() if "TRANSACTIONS" in l))
    return s


def intcalc(post):
    s = Scenario("intcalc")
    print(f"INTCALC / CBACT04C  (PARM={INTCALC_PARM}, inputs = POSTTRAN outputs)")
    shutil.copy(post.jav / "acctdata.txt", s.jav / "acctdata.txt")
    load("tcatbal", post.jav / "tcatbal.txt", s.cob / "tcatbal.ksds")
    load("xref_aix", DATA / "cardxref.txt", s.cob / "xref.ksds")
    load("acct", post.jav / "acctdata.txt", s.cob / "acct.ksds")
    load("discgrp", DATA / "discgrp.txt", s.cob / "discgrp.ksds")
    cob = run([WORK / "bin" / "CBACT04C", INTCALC_PARM], check=False, env=cobol_env({
        "TCATBALF": s.cob / "tcatbal.ksds", "XREFFILE": s.cob / "xref.ksds", "ACCTFILE": s.cob / "acct.ksds",
        "DISCGRP": s.cob / "discgrp.ksds", "TRANSACT": s.cob / "systran.fixed"}))
    unload("acct", s.cob / "acct.ksds", s.cob / "acctdata.txt")
    fixed_to_lines(s.cob / "systran.fixed", s.cob / "systran.txt", 350)
    jav = java("CBACT04C", {
        "TCATBALF": post.jav / "tcatbal.txt", "XREFFILE": DATA / "cardxref.txt",
        "ACCTFILE": s.jav / "acctdata.txt", "DISCGRP": DATA / "discgrp.txt",
        "TRANSACT": s.jav / "systran.txt"}, parm=INTCALC_PARM)
    s.compare_rc(cob.returncode, jav.returncode)
    s.compare("systran.txt", s.cob / "systran.txt", s.jav / "systran.txt",
              ORIG_TS_HUNDREDTHS + PROC_TS_HUNDREDTHS)
    s.compare("acctdata.txt", s.cob / "acctdata.txt", s.jav / "acctdata.txt")
    return s


def tranrept(name, transact_files, date_range, dateparm, title):
    s = Scenario(name)
    print(f"TRANREPT / CBTRN03C  ({title})")
    sort_step(transact_files, s.jav / "transact.daly.txt", date_range)
    (s.jav / "dateparm.txt").write_text(dateparm)
    lines_to_fixed(s.jav / "transact.daly.txt", s.cob / "transact.daly.fixed", 350)
    lines_to_fixed(s.jav / "dateparm.txt", s.cob / "dateparm.fixed", 80)
    load("xref", DATA / "cardxref.txt", s.cob / "xref.ksds")
    load("trantype", DATA / "trantype.txt", s.cob / "trantype.ksds")
    load("trancatg", DATA / "trancatg.txt", s.cob / "trancatg.ksds")
    cob = run([WORK / "bin" / "CBTRN03C"], check=False, env=cobol_env({
        "TRANFILE": s.cob / "transact.daly.fixed", "CARDXREF": s.cob / "xref.ksds",
        "TRANTYPE": s.cob / "trantype.ksds", "TRANCATG": s.cob / "trancatg.ksds",
        "DATEPARM": s.cob / "dateparm.fixed", "TRANREPT": s.cob / "tranrept.fixed"}))
    fixed_to_lines(s.cob / "tranrept.fixed", s.cob / "tranrept.txt", 133)
    jav = java("CBTRN03C", {
        "TRANFILE": s.jav / "transact.daly.txt", "CARDXREF": DATA / "cardxref.txt",
        "TRANTYPE": DATA / "trantype.txt", "TRANCATG": DATA / "trancatg.txt",
        "DATEPARM": s.jav / "dateparm.txt", "TRANREPT": s.jav / "tranrept.txt"})
    s.compare_rc(cob.returncode, jav.returncode)
    s.compare("tranrept.txt", s.cob / "tranrept.txt", s.jav / "tranrept.txt")
    return s


def update_golden(post, calc, report):
    """Stores the COBOL outputs (and the report's sorted input) as the expected results of GoldenParityTest."""
    shutil.rmtree(GOLDEN, ignore_errors=True)
    files = {
        "posttran/expected": [post.cob / f for f in ("transact.txt", "dalyrejs.txt", "acctdata.txt", "tcatbal.txt")],
        "intcalc/expected": [calc.cob / f for f in ("systran.txt", "acctdata.txt")],
        "tranrept/input": [report.jav / "transact.daly.txt", report.jav / "dateparm.txt"],
        "tranrept/expected": [report.cob / "tranrept.txt"],
    }
    for target, sources in files.items():
        (GOLDEN / target).mkdir(parents=True)
        for src in sources:
            shutil.copy(src, GOLDEN / target / src.name)
    print(f"Updated golden files in {GOLDEN.relative_to(BATCH)}")


def main():
    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True)
    build()
    post = posttran()
    calc = intcalc(post)
    daily = [post.jav / "transact.txt", calc.jav / "systran.txt"]
    start, end = REPORT_RANGE
    scenarios = [
        post, calc,
        tranrept("tranrept", daily, REPORT_RANGE, f"{start} {end}\n", "posted + interest transactions"),
        tranrept("tranrept-unfiltered", daily + [DATA / "dailytran.txt"], None, f"{start} {end}\n",
                 "unfiltered input: out-of-range record ends the report"),
        tranrept("tranrept-no-dateparm", daily, REPORT_RANGE, "", "empty DATEPARM"),
    ]
    failed = [f"{s.name}: {f}" for s in scenarios for f in s.failures]
    if "--update-golden" in sys.argv and not failed:
        update_golden(post, calc, scenarios[2])
    print("\nPARITY " + ("FAILED: " + ", ".join(failed) if failed else "OK: every output and return code matches the COBOL"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
