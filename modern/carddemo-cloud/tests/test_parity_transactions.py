# Synthetic data: no PHI
"""Parity: transaction list/view/add and bill payment (COTRN00C-02C, COBIL00C)."""

from __future__ import annotations

import pytest
from fixtures import bank
from test_parity_users import ca, run

from carddemo.online.transactions import COBIL00C
from parity.online import Conversation, Step


def uca(**extra) -> str:
    return ca("U", frm="COMEN01C", tranid="CM00", **extra)


@pytest.mark.parametrize("n", [0, 1, 9, 10, 11, 20, 21])
def test_tran_list_paging(cobol, tmp_path, n):
    conv = Conversation(cobol, tmp_path, bank(n))
    steps = [Step("COTRN00C", commarea=uca())]
    steps += [
        Step("COTRN00C", aid, fields={})
        for aid in ["PF8", "PF8", "PF8", "PF7", "PF7", "PF7", "PF8", "PF3"]
    ]
    assert run(conv, steps) == []


@pytest.mark.parametrize(
    "fields",
    [
        {"TRNIDIN": "0000000000000005"},
        {"TRNIDIN": "0000000000000099"},
        {"TRNIDIN": "abc"},
        {"TRNIDIN": "5"},
        {"SEL0002": "S"},
        {"SEL0003": "s"},
        {"SEL0001": "X"},
        {},
    ],
)
def test_tran_list_enter(cobol, tmp_path, fields):
    conv = Conversation(cobol, tmp_path, bank(15))
    assert (
        run(
            conv,
            [
                Step("COTRN00C", commarea=uca()),
                Step("COTRN00C", fields=fields),
                Step("COTRN00C", "PF8", fields={}),
            ],
        )
        == []
    )


def test_tran_list_to_view(cobol, tmp_path):
    conv = Conversation(cobol, tmp_path, bank(15))
    diffs = conv.step(Step("COTRN00C", commarea=uca()))
    tran_id = conv.outcomes[-1][1].screens[-1][1]["TRNID04O"]
    diffs += conv.step(Step("COTRN00C", fields={"SEL0004": "S", "TRNID04": tran_id}))
    assert [side.xctl for side in conv.outcomes[-1]] == ["COTRN01C", "COTRN01C"]
    steps = [
        Step("COTRN01C"),
        Step("COTRN01C", "PF5", fields={}),
        Step("COTRN00C"),
        Step("COTRN00C", "PF5", fields={}),
    ]
    assert diffs + run(conv, steps) == []


@pytest.mark.parametrize(
    "aid,fields,fault",
    [
        ("ENTER", {"TRNIDIN": "0000000000000007"}, None),
        ("ENTER", {"TRNIDIN": ""}, None),
        ("ENTER", {"TRNIDIN": "0000000000000999"}, None),
        ("PF4", {"TRNIDIN": "1"}, None),
        ("PF3", {}, None),
        ("PF9", {}, None),
        ("ENTER", {"TRNIDIN": "0000000000000007"}, "READ TRANSACT 17"),
    ],
)
def test_tran_view(cobol, tmp_path, aid, fields, fault):
    conv = Conversation(cobol, tmp_path, bank(10))
    assert (
        run(
            conv,
            [
                Step("COTRN01C", commarea=uca()),
                Step("COTRN01C", aid, fields=fields, faults=[fault] if fault else []),
            ],
        )
        == []
    )


GOOD = {
    "ACTIDIN": "00000000001",
    "TTYPCD": "01",
    "TCATCD": "0001",
    "TRNSRC": "POS TERM",
    "TDESC": "TEST PURCHASE",
    "TRNAMT": "+00000042.10",
    "TORIGDT": "2024-03-01",
    "TPROCDT": "2024-03-02",
    "MID": "123456789",
    "MNAME": "TEST MERCHANT",
    "MCITY": "TESTVILLE",
    "MZIP": "00000",
    "CONFIRM": "Y",
}

ADD_CASES = [
    GOOD,
    {**GOOD, "CONFIRM": ""},
    {**GOOD, "CONFIRM": "N"},
    {**GOOD, "CONFIRM": "x"},
    {**GOOD, "ACTIDIN": "", "CARDNIN": "4000000000000002"},
    {**GOOD, "ACTIDIN": "", "CARDNIN": "4000000000009999"},
    {**GOOD, "ACTIDIN": "", "CARDNIN": "40000x"},
    {**GOOD, "ACTIDIN": "1"},
    {**GOOD, "ACTIDIN": "00000000099"},
    {**GOOD, "ACTIDIN": "00000000005"},
    {**GOOD, "ACTIDIN": "abc"},
    {**GOOD, "ACTIDIN": ""},
    *(
        {**GOOD, f: ""}
        for f in [
            "TTYPCD",
            "TCATCD",
            "TRNSRC",
            "TDESC",
            "TRNAMT",
            "TORIGDT",
            "TPROCDT",
            "MID",
            "MNAME",
            "MCITY",
            "MZIP",
        ]
    ),
    {**GOOD, "TTYPCD": "A1"},
    {**GOOD, "TCATCD": "12"},
    {**GOOD, "TRNAMT": "42.10"},
    {**GOOD, "TRNAMT": "-00000042.10"},
    {**GOOD, "TRNAMT": "+0000004x.10"},
    {**GOOD, "TRNAMT": "+99999999.99"},
    {**GOOD, "TORIGDT": "2024/03/01"},
    {**GOOD, "TPROCDT": "20240302"},
    {**GOOD, "MID": "12345678A"},
    {**GOOD, "MID": "1234"},
]


@pytest.mark.parametrize("fields", ADD_CASES, ids=range(len(ADD_CASES)))
def test_tran_add(cobol, tmp_path, fields):
    conv = Conversation(cobol, tmp_path, bank(12))
    assert run(conv, [Step("COTRN02C", commarea=uca()), Step("COTRN02C", fields=fields)]) == []


@pytest.mark.parametrize("result", ["BAD-DATE-VALUE", "UNSUPP-RANGE", "NON-NUMERIC", "XYZ"])
def test_tran_add_date_service(cobol, tmp_path, result):
    conv = Conversation(cobol, tmp_path, bank(3))
    assert (
        run(
            conv,
            [
                Step("COTRN02C", commarea=uca()),
                Step("COTRN02C", fields=GOOD, env={"CEEDAYS_RESULT": result}),
            ],
        )
        == []
    )


@pytest.mark.parametrize(
    "aid,n,fault",
    [
        ("PF5", 5, None),
        ("PF5", 0, None),
        ("PF4", 5, None),
        ("PF3", 5, None),
        ("PF2", 5, None),
        ("ENTER", 0, None),
        ("ENTER", 5, "WRITE TRANSACT 17"),
        ("ENTER", 5, "WRITE TRANSACT 14"),
        ("ENTER", 5, "STARTBR TRANSACT 17"),
        ("ENTER", 5, "READPREV TRANSACT 17"),
        ("ENTER", 5, "READ CXACAIX 17"),
    ],
)
def test_tran_add_keys(cobol, tmp_path, aid, n, fault):
    conv = Conversation(cobol, tmp_path, bank(n))
    assert (
        run(
            conv,
            [
                Step("COTRN02C", commarea=uca()),
                Step("COTRN02C", aid, fields=GOOD, faults=[fault] if fault else []),
            ],
        )
        == []
    )


def test_tran_add_preselected_card(cobol, tmp_path):
    from carddemo.online.transactions import COTRN02C

    r = COTRN02C.LAYOUT.wrap()
    r.raw = uca().ljust(r.layout.length)
    r["CDEMO-CT02-TRN-SELECTED"] = "4000000000000001"
    conv = Conversation(cobol, tmp_path, bank(3))
    assert run(conv, [Step("COTRN02C", commarea=r.raw)]) == []


@pytest.mark.parametrize(
    "fields",
    [
        {"ACTIDIN": "00000000001"},
        {"ACTIDIN": "00000000001", "CONFIRM": "Y"},
        {"ACTIDIN": "00000000001", "CONFIRM": "y"},
        {"ACTIDIN": "00000000001", "CONFIRM": "N"},
        {"ACTIDIN": "00000000001", "CONFIRM": "Q"},
        {"ACTIDIN": "00000000002", "CONFIRM": "Y"},
        {"ACTIDIN": "00000000003", "CONFIRM": "Y"},
        {"ACTIDIN": "00000000004", "CONFIRM": "Y"},
        {"ACTIDIN": "00000000005", "CONFIRM": "Y"},
        {"ACTIDIN": "00000000099", "CONFIRM": "Y"},
        {"ACTIDIN": "1", "CONFIRM": "Y"},
        {"ACTIDIN": "", "CONFIRM": "Y"},
        {},
    ],
)
def test_bill_pay(cobol, tmp_path, fields):
    conv = Conversation(cobol, tmp_path, bank(12))
    assert run(conv, [Step("COBIL00C", commarea=uca()), Step("COBIL00C", fields=fields)]) == []


@pytest.mark.parametrize(
    "aid,n,fault",
    [
        ("PF3", 3, None),
        ("PF4", 3, None),
        ("PF12", 3, None),
        ("ENTER", 0, None),
        ("ENTER", 3, "WRITE TRANSACT 17"),
        ("ENTER", 3, "REWRITE ACCTDAT 17"),
        ("ENTER", 3, "READ ACCTDAT 17"),
        ("ENTER", 3, "READ CXACAIX 17"),
        ("ENTER", 3, "STARTBR TRANSACT 17"),
        ("ENTER", 3, "WRITE TRANSACT 14"),
    ],
)
def test_bill_pay_keys(cobol, tmp_path, aid, n, fault):
    conv = Conversation(cobol, tmp_path, bank(n))
    assert (
        run(
            conv,
            [
                Step("COBIL00C", commarea=uca()),
                Step(
                    "COBIL00C",
                    aid,
                    fields={"ACTIDIN": "00000000001", "CONFIRM": "Y"},
                    faults=[fault] if fault else [],
                ),
            ],
        )
        == []
    )


def test_confirmation_focus_is_compared(cobol, tmp_path, monkeypatch):
    steps = [Step("COBIL00C", commarea=uca()), Step("COBIL00C", fields={"ACTIDIN": "00000000001"})]
    conv = Conversation(cobol, tmp_path / "ok", bank(3))
    assert run(conv, steps) == []
    assert [side.screens[-1][2] for side in conv.outcomes[-1]] == ["CONFIRM", "CONFIRM"]
    send = COBIL00C.send_screen

    def lose_focus(self):
        self.map.cursor["CONFIRM"] = 0
        send(self)

    monkeypatch.setattr(COBIL00C, "send_screen", lose_focus)
    diffs = run(Conversation(cobol, tmp_path / "seeded", bank(3)), steps)
    assert any("cursor: cobol=CONFIRM modern=" in d for d in diffs)


def test_bill_pay_twice(cobol, tmp_path):
    conv = Conversation(cobol, tmp_path, bank(4))
    f = {"ACTIDIN": "00000000001", "CONFIRM": "Y"}
    assert (
        run(
            conv,
            [
                Step("COBIL00C", commarea=uca()),
                Step("COBIL00C", fields=f),
                Step("COBIL00C", fields=f),
            ],
        )
        == []
    )
