# Synthetic data: no PHI
"""Parity: credit card list (COCRDLIC), 7 rows per page with PF7/PF8 and filters."""

from __future__ import annotations

import pytest
from fixtures import cards
from test_parity_transactions import uca
from test_parity_users import ca, run

from parity.online import Conversation, Step


def files(n: int) -> dict[str, list[str]]:
    rows = cards(n)
    return {"CARDDAT": rows, "CARDAIX": rows}


@pytest.mark.parametrize("n", [0, 1, 6, 7, 8, 14, 15, 22])
def test_card_list_paging(cobol, tmp_path, n):
    conv = Conversation(cobol, tmp_path, files(n))
    steps = [Step("COCRDLIC", commarea=uca())]
    steps += [
        Step("COCRDLIC", aid, fields={})
        for aid in ["PF8", "PF8", "PF8", "PF8", "PF7", "PF7", "PF7", "PF7", "PF8", "ENTER", "PF7"]
    ]
    assert run(conv, steps) == []


@pytest.mark.parametrize(
    "fields",
    [
        {"ACCTSID": "00000000002"},
        {"ACCTSID": "2"},
        {"ACCTSID": "abc"},
        {"ACCTSID": "00000000000"},
        {"ACCTSID": "00000000099"},
        {"CARDSID": "4000000000000003"},
        {"CARDSID": "40000x"},
        {"CARDSID": "4000000000000999"},
        {"ACCTSID": "abc", "CARDSID": "xyz"},
        {"ACCTSID": "00000000003", "CARDSID": "4000000000000002"},
        {"ACCTSID": "00000000003", "CARDSID": "4000000000000007"},
        {"CRDSEL2": "S"},
        {"CRDSEL1": "U"},
        {"CRDSEL7": "S"},
        {"CRDSEL1": "S", "CRDSEL3": "U"},
        {"CRDSEL1": "X"},
        {"CRDSEL4": "x"},
        {"CRDSEL2": "s"},
        {"CRDSEL1": "X", "CRDSEL2": "S"},
        {"ACCTSID": "abc", "CRDSEL2": "S"},
    ],
)
def test_card_list_enter(cobol, tmp_path, fields):
    conv = Conversation(cobol, tmp_path, files(20))
    assert (
        run(
            conv,
            [
                Step("COCRDLIC", commarea=uca()),
                Step("COCRDLIC", fields=fields),
                Step("COCRDLIC", "PF8", fields={}),
                Step("COCRDLIC", "PF7", fields={}),
            ],
        )
        == []
    )


@pytest.mark.parametrize("aid", ["PF3", "PF15", "PF5", "CLEAR", "PF20"])
def test_card_list_keys(cobol, tmp_path, aid):
    conv = Conversation(cobol, tmp_path, files(9))
    assert run(conv, [Step("COCRDLIC", commarea=uca()), Step("COCRDLIC", aid, fields={})]) == []


def test_card_list_filtered_paging(cobol, tmp_path):
    conv = Conversation(cobol, tmp_path, files(40))
    f = {"ACCTSID": "00000000002"}
    assert (
        run(
            conv,
            [
                Step("COCRDLIC", commarea=uca()),
                Step("COCRDLIC", fields=f),
                Step("COCRDLIC", "PF8", fields=f),
                Step("COCRDLIC", "PF8", fields=f),
                Step("COCRDLIC", "PF7", fields=f),
                Step("COCRDLIC", "PF7", fields=f),
            ],
        )
        == []
    )


@pytest.mark.parametrize("fault", ["READNEXT CARDDAT 17", "READPREV CARDDAT 17"])
def test_card_list_faults(cobol, tmp_path, fault):
    conv = Conversation(cobol, tmp_path, files(20))
    assert (
        run(
            conv,
            [
                Step("COCRDLIC", commarea=uca()),
                Step("COCRDLIC", "PF8", fields={}),
                Step("COCRDLIC", "PF7", fields={}, faults=[fault]),
            ],
        )
        == []
    )


def test_card_list_no_commarea(cobol, tmp_path):
    conv = Conversation(cobol, tmp_path, files(3))
    assert run(conv, [Step("COCRDLIC", commarea=None)]) == []


def from_list(acct: int, card: str) -> str:
    from decimal import Decimal

    return ca(
        "U",
        frm="COCRDLIC",
        tranid="CCLI",
        **{
            "CDEMO-ACCT-ID": Decimal(acct),
            "CDEMO-CARD-NUM": Decimal(card),
            "CDEMO-LAST-MAPSET": "COCRDLI",
            "CDEMO-LAST-MAP": "CCRDLIA",
        },
    )


@pytest.mark.parametrize(
    "acct,card", [(2, "4000000000000001"), (9, "4000000000000003"), (2, "4000000000000999")]
)
def test_card_view_from_list(cobol, tmp_path, acct, card):
    conv = Conversation(cobol, tmp_path, files(8))
    assert (
        run(
            conv,
            [
                Step("COCRDSLC", commarea=from_list(acct, card)),
                Step("COCRDSLC", fields={}),
                Step("COCRDSLC", "PF3", fields={}),
            ],
        )
        == []
    )


@pytest.mark.parametrize(
    "fields",
    [
        {},
        {"ACCTSID": "00000000002", "CARDSID": "4000000000000001"},
        {"ACCTSID": "00000000002"},
        {"CARDSID": "4000000000000001"},
        {"ACCTSID": "*", "CARDSID": "*"},
        {"ACCTSID": "abc", "CARDSID": "4000000000000001"},
        {"ACCTSID": "00000000002", "CARDSID": "x1"},
        {"ACCTSID": "00000000000", "CARDSID": "0000000000000000"},
        {"ACCTSID": "00000000002", "CARDSID": "4000000000000999"},
    ],
)
def test_card_view_from_menu(cobol, tmp_path, fields):
    conv = Conversation(cobol, tmp_path, files(8))
    assert (
        run(
            conv,
            [
                Step("COCRDSLC", commarea=uca()),
                Step("COCRDSLC", fields=fields),
                Step("COCRDSLC", "PF5", fields=fields),
                Step("COCRDSLC", "PF3", fields={}),
            ],
        )
        == []
    )


def test_card_view_read_fault(cobol, tmp_path):
    conv = Conversation(cobol, tmp_path, files(8))
    assert (
        run(
            conv,
            [
                Step(
                    "COCRDSLC",
                    commarea=from_list(2, "4000000000000001"),
                    faults=["READ CARDDAT 17"],
                )
            ],
        )
        == []
    )


def test_card_list_select_then_view(cobol, tmp_path):
    conv = Conversation(cobol, tmp_path, files(10))
    assert (
        run(
            conv,
            [
                Step("COCRDLIC", commarea=uca()),
                Step("COCRDLIC", fields={"CRDSEL3": "S"}),
                Step("COCRDSLC"),
                Step("COCRDSLC", "PF3", fields={}),
                Step("COCRDLIC"),
            ],
        )
        == []
    )


def upd_from_list(acct: int, card: str) -> str:
    return from_list(acct, card)


CARD1 = {"ACCTSID": "00000000002", "CARDSID": "4000000000000001", "EXPDAY": "31"}
GOOD = {**CARD1, "CRDNAME": "TEST NEW NAME", "CRDSTCD": "N", "EXPMON": "11", "EXPYEAR": "2031"}


def test_card_update_happy_path(cobol, tmp_path):
    conv = Conversation(cobol, tmp_path, files(8))
    assert (
        run(
            conv,
            [
                Step("COCRDUPC", commarea=upd_from_list(2, "4000000000000001")),
                Step("COCRDUPC", fields=GOOD),
                Step("COCRDUPC", "PF5", fields=GOOD),
                Step("COCRDUPC", fields={}),
            ],
        )
        == []
    )


@pytest.mark.parametrize(
    "change",
    [
        {"CRDNAME": ""},
        {"CRDNAME": "*"},
        {"CRDNAME": "TEST 123"},
        {"CRDNAME": "test lower name"},
        {"CRDSTCD": "X"},
        {"CRDSTCD": ""},
        {"CRDSTCD": "y"},
        {"EXPMON": "13"},
        {"EXPMON": "00"},
        {"EXPMON": "1"},
        {"EXPMON": "ab"},
        {"EXPYEAR": "1900"},
        {"EXPYEAR": "abcd"},
        {"EXPYEAR": "0000"},
        {"EXPYEAR": "2100"},
        {"CRDNAME": "", "CRDSTCD": "X", "EXPMON": "99"},
    ],
)
def test_card_update_validation(cobol, tmp_path, change):
    conv = Conversation(cobol, tmp_path, files(8))
    bad = {**GOOD, **change}
    assert (
        run(
            conv,
            [
                Step("COCRDUPC", commarea=upd_from_list(2, "4000000000000001")),
                Step("COCRDUPC", fields=bad),
                Step("COCRDUPC", "PF5", fields=bad),
                Step("COCRDUPC", fields=GOOD),
                Step("COCRDUPC", "PF12", fields=GOOD),
                Step("COCRDUPC", fields=GOOD),
            ],
        )
        == []
    )


def test_card_update_no_change(cobol, tmp_path):
    conv = Conversation(cobol, tmp_path, files(8))
    same = {
        **CARD1,
        "CRDNAME": "test cardholder 2",
        "CRDSTCD": "Y",
        "EXPMON": "12",
        "EXPYEAR": "2030",
    }
    assert (
        run(
            conv,
            [
                Step("COCRDUPC", commarea=upd_from_list(2, "4000000000000001")),
                Step("COCRDUPC", fields=same),
                Step("COCRDUPC", "PF5", fields=same),
                Step("COCRDUPC", "PF3", fields={}),
            ],
        )
        == []
    )


@pytest.mark.parametrize(
    "keys",
    [
        {},
        {"ACCTSID": "00000000002", "CARDSID": "4000000000000001"},
        {"ACCTSID": "00000000002"},
        {"CARDSID": "4000000000000001"},
        {"ACCTSID": "abc", "CARDSID": "4000000000000001"},
        {"ACCTSID": "00000000002", "CARDSID": "x"},
        {"ACCTSID": "*", "CARDSID": "*"},
        {"ACCTSID": "00000000002", "CARDSID": "4000000000000999"},
    ],
)
def test_card_update_from_menu(cobol, tmp_path, keys):
    conv = Conversation(cobol, tmp_path, files(8))
    edit = {
        **keys,
        "CRDNAME": "TEST OTHER",
        "CRDSTCD": "Y",
        "EXPMON": "01",
        "EXPYEAR": "2029",
        "EXPDAY": "31",
    }
    assert (
        run(
            conv,
            [
                Step("COCRDUPC", commarea=uca()),
                Step("COCRDUPC", fields=keys),
                Step("COCRDUPC", fields=edit),
                Step("COCRDUPC", "PF5", fields=edit),
                Step("COCRDUPC", "PF7", fields={}),
                Step("COCRDUPC", "PF3", fields={}),
            ],
        )
        == []
    )


@pytest.mark.parametrize("fault", ["READ CARDDAT 17", "REWRITE CARDDAT 17"])
def test_card_update_faults(cobol, tmp_path, fault):
    conv = Conversation(cobol, tmp_path, files(8))
    assert (
        run(
            conv,
            [
                Step("COCRDUPC", commarea=upd_from_list(2, "4000000000000001")),
                Step("COCRDUPC", fields=GOOD),
                Step("COCRDUPC", "PF5", fields=GOOD, faults=[fault]),
                Step("COCRDUPC", fields=GOOD),
            ],
        )
        == []
    )


def test_card_update_no_commarea(cobol, tmp_path):
    conv = Conversation(cobol, tmp_path, files(3))
    assert run(conv, [Step("COCRDUPC", commarea=None)]) == []
