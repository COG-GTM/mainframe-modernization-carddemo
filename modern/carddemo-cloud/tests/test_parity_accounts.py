# Synthetic data: no PHI
"""Parity: account view (COACTVWC) and transaction reports (CORPT00C)."""

from __future__ import annotations

import pytest
from fixtures import bank
from test_parity_transactions import uca
from test_parity_users import run

from parity.online import Conversation, Step


@pytest.mark.parametrize(
    "acct",
    [
        "",
        "*",
        "abc",
        "00000000000",
        "00000000001",
        "00000000003",
        "00000000005",
        "00000000006",
        "00000000099",
        "1",
        "12345678901",
    ],
)
def test_account_view(cobol, tmp_path, acct):
    conv = Conversation(cobol, tmp_path, bank(3))
    assert (
        run(
            conv,
            [
                Step("COACTVWC", commarea=uca()),
                Step("COACTVWC", fields={"ACCTSID": acct}),
                Step("COACTVWC", fields={}),
            ],
        )
        == []
    )


@pytest.mark.parametrize("aid", ["PF3", "PF15", "PF5", "PA1", "CLEAR"])
def test_account_view_keys(cobol, tmp_path, aid):
    conv = Conversation(cobol, tmp_path, bank(3))
    assert (
        run(
            conv,
            [
                Step("COACTVWC", commarea=uca()),
                Step("COACTVWC", aid, fields={"ACCTSID": "00000000001"}),
            ],
        )
        == []
    )


@pytest.mark.parametrize("fault", ["READ CXACAIX 17", "READ ACCTDAT 17", "READ CUSTDAT 17"])
def test_account_view_faults(cobol, tmp_path, fault):
    conv = Conversation(cobol, tmp_path, bank(3))
    assert (
        run(
            conv,
            [
                Step("COACTVWC", commarea=uca()),
                Step("COACTVWC", fields={"ACCTSID": "00000000001"}, faults=[fault]),
            ],
        )
        == []
    )


def test_account_view_odd_context(cobol, tmp_path):
    raw = uca().ljust(160)
    raw = raw[:33] + "7" + raw[34:]  # CDEMO-PGM-CONTEXT: neither 0 nor 1
    conv = Conversation(cobol, tmp_path, bank(3))
    assert run(conv, [Step("COACTVWC", commarea=raw), Step("COACTVWC", "PF3", commarea=raw)]) == []


R = {"MONTHLY": "", "YEARLY": "", "CUSTOM": "", "CONFIRM": "Y"}
CUSTOM = {
    **R,
    "CUSTOM": "X",
    "SDTMM": "01",
    "SDTDD": "15",
    "SDTYYYY": "2024",
    "EDTMM": "02",
    "EDTDD": "29",
    "EDTYYYY": "2024",
}
REPORT_CASES = [
    {**R, "MONTHLY": "X"},
    {**R, "YEARLY": "X"},
    {**R, "MONTHLY": "X", "CONFIRM": ""},
    {**R, "MONTHLY": "X", "CONFIRM": "n"},
    {**R, "YEARLY": "X", "CONFIRM": "Q"},
    R,
    CUSTOM,
    *({**CUSTOM, f: ""} for f in ["SDTMM", "SDTDD", "SDTYYYY", "EDTMM", "EDTDD", "EDTYYYY"]),
    {**CUSTOM, "SDTMM": "13"},
    {**CUSTOM, "SDTDD": "32"},
    {**CUSTOM, "EDTMM": "99"},
    {**CUSTOM, "EDTDD": "40"},
    {**CUSTOM, "SDTMM": "1"},
    {**CUSTOM, "SDTYYYY": "24"},
    {**CUSTOM, "SDTMM": "ab"},
    {**CUSTOM, "EDTDD": "30", "EDTMM": "02"},
    {**CUSTOM, "CONFIRM": ""},
    {**CUSTOM, "CONFIRM": "x"},
]


@pytest.mark.parametrize("fields", REPORT_CASES, ids=range(len(REPORT_CASES)))
def test_reports(cobol, tmp_path, fields):
    conv = Conversation(cobol, tmp_path, bank(0))
    assert run(conv, [Step("CORPT00C", commarea=uca()), Step("CORPT00C", fields=fields)]) == []


@pytest.mark.parametrize(
    "aid,env,fault",
    [
        ("PF3", {}, None),
        ("PF5", {}, None),
        ("ENTER", {"CEEDAYS_RESULT": "BAD-DATE-VALUE"}, None),
        ("ENTER", {"CEEDAYS_RESULT": "UNSUPP-RANGE"}, None),
        ("ENTER", {}, "WRITEQ JOBS 17"),
    ],
)
def test_reports_keys(cobol, tmp_path, aid, env, fault):
    conv = Conversation(cobol, tmp_path, bank(0))
    assert (
        run(
            conv,
            [
                Step("CORPT00C", commarea=uca()),
                Step("CORPT00C", aid, fields=CUSTOM, env=env, faults=[fault] if fault else []),
            ],
        )
        == []
    )
