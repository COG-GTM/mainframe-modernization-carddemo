# Synthetic data: no PHI
"""Parity: account update (COACTUPC) over the bank() fixtures."""

from __future__ import annotations

import pytest
from fixtures import bank
from test_parity_transactions import uca
from test_parity_users import run

from parity.online import Conversation, Step

# CACTUPA as COACTUPC shows account 1 / customer 1 (FSET fields come back as sent)
SHOWN = {
    "ACCTSID": "00000000001",
    "ACSTTUS": "Y",
    "ACRDLIM": "5000.00",
    "ACSHLIM": "2500.00",
    "ACURBAL": "100.50",
    "ACRCYCR": "0.00",
    "ACRCYDB": "0.00",
    "OPNYEAR": "2020",
    "OPNMON": "01",
    "OPNDAY": "15",
    "EXPYEAR": "2030",
    "EXPMON": "12",
    "EXPDAY": "31",
    "RISYEAR": "2025",
    "RISMON": "01",
    "RISDAY": "15",
    "AADDGRP": "TESTGRP",
    "ACSTNUM": "000000001",
    "ACTSSN1": "900",
    "ACTSSN2": "00",
    "ACTSSN3": "0001",
    "ACSTFCO": "701",
    "DOBYEAR": "1980",
    "DOBMON": "01",
    "DOBDAY": "01",
    "ACSFNAM": "TEST-FIRST1",
    "ACSMNAM": "TEST-M",
    "ACSLNAM": "TEST-LAST1",
    "ACSADL1": "1 TEST STREET",
    "ACSADL2": "SUITE 0",
    "ACSCITY": "TESTVILLE",
    "ACSSTTE": "ZZ",
    "ACSZIPC": "00000",
    "ACSCTRY": "USA",
    "ACSPH1A": "000",
    "ACSPH1B": "555",
    "ACSPH1C": "0100",
    "ACSPH2A": "000",
    "ACSPH2B": "555",
    "ACSPH2C": "0199",
    "ACSGOVT": "TEST-ID-1",
    "ACSEFTC": "0000000000",
    "ACSPFLG": "Y",
}
GOOD = {
    **SHOWN,
    "ACSTTUS": "N",
    "ACRDLIM": "$7,500.25",
    "ACURBAL": "-12.34",
    "ACSFNAM": "TESTFIRST",
    "ACSMNAM": "",
    "ACSLNAM": "TESTLAST",
    "ACTSSN1": "123",
    "ACTSSN2": "45",
    "ACTSSN3": "6789",
    "ACSSTTE": "TX",
    "ACSZIPC": "75001",
    "ACSPH1A": "212",
    "ACSPH2A": "",
    "ACSPH2B": "",
    "ACSPH2C": "",
    "ACSEFTC": "1234567890",
    "ACSTFCO": "455",
    "OPNMON": "2",
    "OPNDAY": "29",
    "OPNYEAR": "2024",
    "AADDGRP": "testgrp2",
}
FETCH = Step("COACTUPC", fields={"ACCTSID": "00000000001"})


def conv(tmp_path, cobol) -> Conversation:
    return Conversation(cobol, tmp_path, bank(1))


def test_account_update_happy_path(cobol, tmp_path):
    assert (
        run(
            conv(tmp_path, cobol),
            [
                Step("COACTUPC", commarea=uca()),
                FETCH,
                Step("COACTUPC", fields=GOOD),
                Step("COACTUPC", "PF5", fields=GOOD),
                Step("COACTUPC", fields={}),
                Step("COACTUPC", fields={"ACCTSID": "00000000001"}),
            ],
        )
        == []
    )


@pytest.mark.parametrize(
    "acct",
    [
        "",
        "*",
        "abc",
        "00000000000",
        "1",
        "00000000003",
        "00000000006",
        "00000000099",
        "0000000000x",
    ],
)
def test_account_update_lookup(cobol, tmp_path, acct):
    assert (
        run(
            conv(tmp_path, cobol),
            [
                Step("COACTUPC", commarea=uca()),
                Step("COACTUPC", fields={"ACCTSID": acct}),
                Step("COACTUPC", "PF12", fields={"ACCTSID": acct}),
                Step("COACTUPC", fields={"ACCTSID": "00000000002"}),
            ],
        )
        == []
    )


@pytest.mark.parametrize(
    "change",
    [
        {"ACSTTUS": ""},
        {"ACSTTUS": "x"},
        {"ACSTTUS": "*"},
        {"ACRDLIM": ""},
        {"ACRDLIM": "12a"},
        {"ACRDLIM": "1,2.3.4"},
        {"ACSHLIM": "-"},
        {"ACURBAL": "5 0"},
        {"ACRCYCR": "10.00CR"},
        {"ACRCYDB": "$-3.5"},
        {"ACRCYDB": "99999999999.99"},
        {"OPNYEAR": ""},
        {"OPNYEAR": "18xx"},
        {"OPNYEAR": "1899"},
        {"OPNMON": ""},
        {"OPNMON": "13"},
        {"OPNMON": "0"},
        {"OPNMON": "a1"},
        {"OPNDAY": ""},
        {"OPNDAY": "32"},
        {"OPNDAY": "x"},
        {"OPNYEAR": "2023", "OPNMON": "02", "OPNDAY": "29"},
        {"OPNYEAR": "1900", "OPNMON": "02", "OPNDAY": "29"},
        {"OPNYEAR": "2000", "OPNMON": "02", "OPNDAY": "29"},
        {"OPNMON": "04", "OPNDAY": "31"},
        {"OPNMON": "02", "OPNDAY": "30"},
        {"EXPMON": " 1"},
        {"RISDAY": "1 "},
        {"DOBYEAR": "2099"},
        {"DOBYEAR": "2026", "DOBMON": "12", "DOBDAY": "31"},
        {"DOBYEAR": "1980", "DOBMON": "12", "DOBDAY": "25"},
        {"ACTSSN1": ""},
        {"ACTSSN1": "000"},
        {"ACTSSN1": "666"},
        {"ACTSSN1": "950"},
        {"ACTSSN1": "950", "ACTSSN2": "ab"},
        {"ACTSSN1": "12a", "ACTSSN2": "ab"},
        {"ACTSSN2": "00"},
        {"ACTSSN3": "12"},
        {"ACSTFCO": "299"},
        {"ACSTFCO": "851"},
        {"ACSTFCO": "abc"},
        {"ACSTFCO": ""},
        {"ACSFNAM": ""},
        {"ACSFNAM": "TEST 1"},
        {"ACSMNAM": "M."},
        {"ACSLNAM": "*"},
        {"ACSADL1": ""},
        {"ACSADL2": ""},
        {"ACSSTTE": "ZZ"},
        {"ACSSTTE": "T1"},
        {"ACSSTTE": "tx"},
        {"ACSZIPC": "1000"},
        {"ACSZIPC": "10001"},
        {"ACSZIPC": "abcde"},
        {"ACSCITY": ""},
        {"ACSCTRY": "U1"},
        {"ACSPH1A": ""},
        {"ACSPH1A": "000"},
        {"ACSPH1A": "800"},
        {"ACSPH1A": "2a2"},
        {"ACSPH1B": ""},
        {"ACSPH1B": "000"},
        {"ACSPH1C": "12"},
        {"ACSPH1C": "0000"},
        {"ACSPH1A": "", "ACSPH1B": "", "ACSPH1C": ""},
        {"ACSPH2C": "0123"},
        {"ACSEFTC": ""},
        {"ACSEFTC": "0000000000"},
        {"ACSEFTC": "12345x"},
        {"ACSPFLG": "Q"},
        {"ACSPFLG": ""},
        {"ACSFNAM": "", "ACSTTUS": "", "ACRDLIM": "x", "ACSZIPC": ""},
        {"ACSTNUM": "999999999"},
        {"ACSGOVT": "test-id-1"},
        {"ACSFNAM": "testfirst"},
    ],
)
def test_account_update_validation(cobol, tmp_path, change):
    bad = {**GOOD, **change}
    assert (
        run(
            conv(tmp_path, cobol),
            [
                Step("COACTUPC", commarea=uca()),
                FETCH,
                Step("COACTUPC", fields=bad),
                Step("COACTUPC", "PF5", fields=bad),
                Step("COACTUPC", fields=GOOD),
                Step("COACTUPC", "PF12", fields=GOOD),
                Step("COACTUPC", fields=GOOD),
                Step("COACTUPC", "PF5", fields=GOOD),
            ],
        )
        == []
    )


@pytest.mark.parametrize(
    "same",
    [
        SHOWN,
        {**SHOWN, "ACSFNAM": "test-first1 ", "AADDGRP": "testgrp"},
        {**SHOWN, "ACRDLIM": "$5,000.00"},
    ],
)
def test_account_update_no_change(cobol, tmp_path, same):
    assert (
        run(
            conv(tmp_path, cobol),
            [
                Step("COACTUPC", commarea=uca()),
                FETCH,
                Step("COACTUPC", fields=same),
                Step("COACTUPC", "PF5", fields=same),
                Step("COACTUPC", "PF3", fields={}),
            ],
        )
        == []
    )


@pytest.mark.parametrize(
    "fault", ["READ ACCTDAT 17", "READ CUSTDAT 17", "REWRITE ACCTDAT 17", "REWRITE CUSTDAT 17"]
)
def test_account_update_faults(cobol, tmp_path, fault):
    assert (
        run(
            conv(tmp_path, cobol),
            [
                Step("COACTUPC", commarea=uca()),
                FETCH,
                Step("COACTUPC", fields=GOOD),
                Step("COACTUPC", "PF5", fields=GOOD, faults=[fault]),
                Step("COACTUPC", fields={}),
                FETCH,
            ],
        )
        == []
    )


@pytest.mark.parametrize("fault", ["READ CXACAIX 17", "READ ACCTDAT 17", "READ CUSTDAT 17"])
def test_account_update_fetch_faults(cobol, tmp_path, fault):
    assert (
        run(
            conv(tmp_path, cobol),
            [
                Step("COACTUPC", commarea=uca()),
                Step("COACTUPC", fields={"ACCTSID": "00000000001"}, faults=[fault]),
            ],
        )
        == []
    )


@pytest.mark.parametrize("aid", ["PF3", "PF5", "PF7", "PF12", "PA1", "CLEAR"])
def test_account_update_keys(cobol, tmp_path, aid):
    assert (
        run(
            conv(tmp_path, cobol),
            [
                Step("COACTUPC", commarea=uca()),
                Step("COACTUPC", aid, fields={"ACCTSID": "00000000001"}),
                Step("COACTUPC", aid, fields=GOOD),
                Step("COACTUPC", aid, fields=GOOD),
            ],
        )
        == []
    )


def test_account_update_no_commarea(cobol, tmp_path):
    assert run(conv(tmp_path, cobol), [Step("COACTUPC", commarea=None)]) == []
