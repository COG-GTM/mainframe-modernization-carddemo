# Synthetic data: no PHI
"""Parity: sign-on, menus and user administration (COSGN00C, COMEN01C, COADM01C,
COUSR00C-03C) against the real COBOL programs."""

from __future__ import annotations

import pytest
from fixtures import users

from carddemo.copybooks import COMMAREA
from parity.online import Conversation, Step


def ca(utype="A", context=0, frm="COADM01C", tranid="CA00", **extra) -> str:
    r = COMMAREA.wrap()
    r["CDEMO-FROM-TRANID"] = tranid
    r["CDEMO-FROM-PROGRAM"] = frm
    r["CDEMO-USER-ID"] = "TEST-ADM" if utype == "A" else "TEST-001"
    r["CDEMO-USER-TYPE"] = utype
    r["CDEMO-PGM-CONTEXT"] = context
    for k, v in extra.items():
        r[k] = v
    return r.raw


def run(conv: Conversation, steps: list[Step]) -> list[str]:
    diffs = []
    for s in steps:
        diffs += conv.step(s)
    return diffs + conv.files_diff()


SIGNON = [
    [Step("COSGN00C", commarea=None)],
    [Step("COSGN00C", fields={}, commarea=" ")],
    [Step("COSGN00C", fields={"USERID": "test-001"}, commarea=" ")],
    [Step("COSGN00C", fields={"USERID": "nobody", "PASSWD": "x"}, commarea=" ")],
    [Step("COSGN00C", fields={"USERID": "test-001", "PASSWD": "wrong"}, commarea=" ")],
    [Step("COSGN00C", fields={"USERID": "test-001", "PASSWD": "testpass"}, commarea=" ")],
    [Step("COSGN00C", fields={"USERID": "TEST-ADM", "PASSWD": "TESTPASS"}, commarea=" ")],
    [Step("COSGN00C", "PF3", fields={}, commarea=" ")],
    [Step("COSGN00C", "PF5", fields={}, commarea=" ")],
    [
        Step(
            "COSGN00C",
            fields={"USERID": "TEST-001", "PASSWD": "TESTPASS"},
            commarea=" ",
            faults=["READ USRSEC 17"],
        )
    ],
]


@pytest.mark.parametrize("steps", SIGNON, ids=range(len(SIGNON)))
def test_signon(cobol, tmp_path, steps):
    assert run(Conversation(cobol, tmp_path, {"USRSEC": users(3)}), steps) == []


MENU_INPUTS = [
    "1",
    "2",
    "3",
    "4",
    "5",
    "6",
    "7",
    "8",
    "9",
    "10",
    "0",
    "11",
    "99",
    "ab",
    " 5",
    "5 ",
    "",
    "1a",
    "05",
]


@pytest.mark.parametrize("opt", MENU_INPUTS)
def test_main_menu_option(cobol, tmp_path, opt):
    conv = Conversation(cobol, tmp_path, {"USRSEC": users(1)})
    steps = [
        Step("COMEN01C", commarea=ca("U", frm="COSGN00C", tranid="CC00")),
        Step("COMEN01C", fields={"OPTION": opt} if opt else {}),
    ]
    assert run(conv, steps) == []


@pytest.mark.parametrize("opt", ["1", "2", "3", "4", "5", "0", "x", ""])
def test_admin_menu_option(cobol, tmp_path, opt):
    conv = Conversation(cobol, tmp_path, {"USRSEC": users(1)})
    steps = [
        Step("COADM01C", commarea=ca("A", frm="COSGN00C", tranid="CC00")),
        Step("COADM01C", fields={"OPTION": opt} if opt else {}),
    ]
    assert run(conv, steps) == []


@pytest.mark.parametrize("program", ["COMEN01C", "COADM01C"])
@pytest.mark.parametrize("aid", ["PF3", "PF7", "CLEAR"])
def test_menu_keys(cobol, tmp_path, program, aid):
    conv = Conversation(cobol, tmp_path, {"USRSEC": users(1)})
    assert (
        run(
            conv,
            [
                Step(program, commarea=None),
                Step(program, commarea=ca(context=1)),
                Step(program, aid, fields={}, commarea=ca(context=1)),
            ],
        )
        == []
    )


# User list: 0, 9, 10, 11, 20 and 23 rows cross every page / look-ahead boundary.
@pytest.mark.parametrize("n", [0, 9, 10, 11, 19, 20, 23])
def test_user_list_paging(cobol, tmp_path, n):
    conv = Conversation(cobol, tmp_path, {"USRSEC": users(n)[1:] if n == 0 else users(n)})
    steps = [Step("COUSR00C", commarea=ca())]
    for aid in ["PF8", "PF8", "PF8", "PF7", "PF7", "PF7", "PF8"]:
        steps.append(Step("COUSR00C", aid, fields={}))
    assert run(conv, steps) == []


@pytest.mark.parametrize(
    "fields",
    [
        {"USRIDIN": "TEST-005"},
        {"USRIDIN": "TEST-999"},
        {"USRIDIN": "A"},
        {"SEL0002": "U"},
        {"SEL0003": "d"},
        {"SEL0001": "X"},
        {"SEL0004": "U", "SEL0005": "D"},
    ],
)
def test_user_list_enter(cobol, tmp_path, fields):
    conv = Conversation(cobol, tmp_path, {"USRSEC": users(12)})
    steps = [Step("COUSR00C", commarea=ca()), Step("COUSR00C", fields=fields)]
    assert run(conv, steps) == []


@pytest.mark.parametrize("aid", ["PF3", "PF5"])
def test_user_list_keys(cobol, tmp_path, aid):
    conv = Conversation(cobol, tmp_path, {"USRSEC": users(3)})
    assert (
        run(
            conv,
            [
                Step("COUSR00C", commarea=ca()),
                Step("COUSR00C", aid, fields={}),
                Step("COUSR00C", commarea=None),
            ],
        )
        == []
    )


FULL_ADD = {
    "FNAME": "TESTNEW",
    "LNAME": "TESTUSER",
    "USERID": "TEST-NEW",
    "PASSWD": "TESTPW",
    "USRTYPE": "U",
}


@pytest.mark.parametrize(
    "fields",
    [
        FULL_ADD,
        {**FULL_ADD, "USERID": "TEST-001"},
        *({k: v for k, v in FULL_ADD.items() if k != drop} for drop in FULL_ADD),
        {},
    ],
)
def test_user_add(cobol, tmp_path, fields):
    conv = Conversation(cobol, tmp_path, {"USRSEC": users(2)})
    assert run(conv, [Step("COUSR01C", commarea=ca()), Step("COUSR01C", fields=fields)]) == []


@pytest.mark.parametrize(
    "aid,fault", [("PF4", None), ("PF3", None), ("PF9", None), ("ENTER", "WRITE USRSEC 17")]
)
def test_user_add_keys(cobol, tmp_path, aid, fault):
    conv = Conversation(cobol, tmp_path, {"USRSEC": users(2)})
    assert (
        run(
            conv,
            [
                Step("COUSR01C", commarea=ca()),
                Step("COUSR01C", aid, fields=FULL_ADD, faults=[fault] if fault else []),
            ],
        )
        == []
    )


UPD = [
    [
        ("ENTER", {"USRIDIN": "TEST-002"}),
        (
            "PF5",
            {
                "USRIDIN": "TEST-002",
                "FNAME": "TESTCHANGED",
                "LNAME": "TESTLAST002",
                "PASSWD": "TESTPASS",
                "USRTYPE": "A",
            },
        ),
    ],
    [
        ("ENTER", {"USRIDIN": "TEST-002"}),
        (
            "PF5",
            {
                "USRIDIN": "TEST-002",
                "FNAME": "TESTFIRST002",
                "LNAME": "TESTLAST002",
                "PASSWD": "TESTPASS",
                "USRTYPE": "U",
            },
        ),
    ],
    [("ENTER", {"USRIDIN": ""}), ("ENTER", {"USRIDIN": "TEST-999"})],
    [("PF5", {"USRIDIN": "TEST-999", "FNAME": "A", "LNAME": "B", "PASSWD": "C", "USRTYPE": "U"})],
    [("PF5", {"USRIDIN": "TEST-001", "FNAME": "A", "LNAME": "B", "PASSWD": "C"})],
    [("PF5", {"USRIDIN": "TEST-001"})],
    [("PF5", {})],
    [
        (
            "PF3",
            {
                "USRIDIN": "TEST-001",
                "FNAME": "TESTPF3",
                "LNAME": "B",
                "PASSWD": "C",
                "USRTYPE": "U",
            },
        )
    ],
    [("PF4", {"USRIDIN": "TEST-001"})],
    [("PF12", {})],
    [("PF2", {})],
]


@pytest.mark.parametrize("script", UPD, ids=range(len(UPD)))
def test_user_update(cobol, tmp_path, script):
    conv = Conversation(cobol, tmp_path, {"USRSEC": users(3)})
    steps = [Step("COUSR02C", commarea=ca())]
    steps += [Step("COUSR02C", aid, fields=f) for aid, f in script]
    assert run(conv, steps) == []


def test_user_update_preselected(cobol, tmp_path):
    conv = Conversation(cobol, tmp_path, {"USRSEC": users(12)})
    diffs = conv.step(Step("COUSR00C", commarea=ca()))
    user_id = conv.outcomes[-1][1].screens[-1][1]["USRID03O"]
    diffs += conv.step(Step("COUSR00C", fields={"SEL0003": "u", "USRID03": user_id}))
    assert [side.xctl for side in conv.outcomes[-1]] == ["COUSR02C", "COUSR02C"]
    steps = [
        Step("COUSR02C"),
        Step("COUSR02C", "PF3", fields={}),
    ]
    assert diffs + run(conv, steps) == []


DEL = [
    [("ENTER", {"USRIDIN": "TEST-002"}), ("PF5", {"USRIDIN": "TEST-002"})],
    [("PF5", {"USRIDIN": "TEST-999"})],
    [("PF5", {})],
    [("ENTER", {})],
    [("PF4", {"USRIDIN": "TEST-002"})],
    [("PF3", {})],
    [("PF12", {})],
    [("PF1", {})],
]


@pytest.mark.parametrize("script", DEL, ids=range(len(DEL)))
def test_user_delete(cobol, tmp_path, script):
    conv = Conversation(cobol, tmp_path, {"USRSEC": users(3)})
    steps = [Step("COUSR03C", commarea=ca())]
    steps += [Step("COUSR03C", aid, fields=f) for aid, f in script]
    assert run(conv, steps) == []


@pytest.mark.parametrize(
    "fault", ["DELETE USRSEC 17", "READ USRSEC 17", "STARTBR USRSEC 17", "REWRITE USRSEC 17"]
)
def test_user_file_errors(cobol, tmp_path, fault):
    conv = Conversation(cobol, tmp_path, {"USRSEC": users(3)})
    steps = [
        Step("COUSR03C", commarea=ca()),
        Step("COUSR03C", "PF5", fields={"USRIDIN": "TEST-001"}, faults=[fault]),
        Step("COUSR02C", commarea=ca()),
        Step(
            "COUSR02C",
            "PF5",
            fields={
                "USRIDIN": "TEST-002",
                "FNAME": "X",
                "LNAME": "Y",
                "PASSWD": "Z",
                "USRTYPE": "U",
            },
            faults=[fault],
        ),
        Step("COUSR00C", commarea=ca(), faults=[fault]),
    ]
    assert run(conv, steps) == []
