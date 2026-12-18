# Synthetic data: no PHI
"""SYNCPOINT ROLLBACK journal and CEEDAYS picture handling."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fixtures import account, bank

from carddemo.cics import NORMAL, NOTFND, Task, run_program
from carddemo.dates import BAD_DATE_VALUE, INSUFFICIENT, NON_NUMERIC, VALID, ceedays
from parity.online import load_modern, modern_records


def changed(raw: str, status: str) -> str:
    return raw[:11] + status + raw[12:]


def test_rollback_undoes_every_change_since_last_syncpoint():
    files = load_modern(bank(0))
    task = SimpleNamespace(files=files)
    before = modern_records(files, "ACCTDAT")
    one = files.read("ACCTDAT", "00000000001", update=True)[1]
    assert files.rewrite("ACCTDAT", changed(one, "N")) == NORMAL
    Task.syncpoint(task)  # commit: survives the later rollback
    committed = modern_records(files, "ACCTDAT")
    for status in ("A", "B"):  # two rewrites of the same key
        raw = files.read("ACCTDAT", "00000000002", update=True)[1]
        assert files.rewrite("ACCTDAT", changed(raw, status)) == NORMAL
    assert files.write("ACCTDAT", account(77)) == NORMAL
    files.read("ACCTDAT", "00000000003", update=True)
    assert files.delete("ACCTDAT") == NORMAL
    assert files.read("ACCTDAT", "00000000003")[0] == NOTFND
    Task.syncpoint(task, rollback=True)
    assert modern_records(files, "ACCTDAT") == committed != before
    Task.syncpoint(task, rollback=True)  # nothing left to undo
    assert modern_records(files, "ACCTDAT") == committed


def test_abending_task_backs_out_its_unit_of_work():
    files = load_modern(bank(1))
    before = modern_records(files, "ACCTDAT")

    def half_save(t: Task) -> None:
        raw = t.files.read("ACCTDAT", "00000000001", update=True)[1]
        assert raw is not None
        assert t.files.rewrite("ACCTDAT", changed(raw, "N")) == NORMAL
        raise RuntimeError("store failed before CUSTDAT was rewritten")

    task = Task("COACTUPC", files, "ENTER", None, None, None)
    with pytest.raises(RuntimeError):
        run_program(half_save, task)
    assert modern_records(files, "ACCTDAT") == before


@pytest.mark.parametrize(
    "date,picture,want",
    [
        ("20240229", "YYYYMMDD", VALID),
        ("20230229", "YYYYMMDD", BAD_DATE_VALUE),
        ("2024-02-29", "YYYYMMDD", NON_NUMERIC),
        ("        ", "YYYYMMDD", INSUFFICIENT),
        ("2024-02-29", "YYYY-MM-DD", VALID),
        ("20240229  ", "YYYY-MM-DD", NON_NUMERIC),
    ],
)
def test_ceedays_pictures(date, picture, want):
    assert ceedays(date, picture) == want
