"""COACTUPC: account + customer update (CAUP) - fetch, field edits, PF5 commit."""

import pytest

from harness.cics import commarea
from harness.records import ACCOUNT, CUSTOMER, XREF

CARD = "4111111111111111"


def acct(**kw):
    return ACCOUNT.build(**{"ACCT-ID": 1, "ACCT-ACTIVE-STATUS": "Y", "ACCT-CURR-BAL": 100,
                            "ACCT-CREDIT-LIMIT": 5000, "ACCT-CASH-CREDIT-LIMIT": 1000,
                            "ACCT-OPEN-DATE": "2020-01-15", "ACCT-EXPIRAION-DATE": "2027-01-31",
                            "ACCT-REISSUE-DATE": "2024-01-31", "ACCT-GROUP-ID": "GOLD", **kw})


@pytest.fixture
def region(cics):
    cics.dataset("CXACAIX", XREF, [XREF.build(**{"XREF-CARD-NUM": CARD, "XREF-CUST-ID": 7,
                                                 "XREF-ACCT-ID": 1})], key=XREF.alt_key)
    cics.dataset("ACCTDAT", ACCOUNT, [acct()])
    cics.dataset("CUSTDAT", CUSTOMER, [CUSTOMER.build(**{
        "CUST-ID": 7, "CUST-FIRST-NAME": "Ada", "CUST-LAST-NAME": "Lovelace",
        "CUST-ADDR-LINE-1": "1 Main St", "CUST-ADDR-LINE-3": "Austin",
        "CUST-ADDR-STATE-CD": "TX", "CUST-ADDR-COUNTRY-CD": "USA", "CUST-ADDR-ZIP": "78701",
        "CUST-PHONE-NUM-1": "(512)555-0100", "CUST-PHONE-NUM-2": "(512)555-0101",
        "CUST-SSN": 123456789, "CUST-GOVT-ISSUED-ID": "DL123", "CUST-EFT-ACCOUNT-ID": "0000000001",
        "CUST-PRI-CARD-HOLDER-IND": "Y", "CUST-FICO-CREDIT-SCORE": 780,
        "CUST-DOB-YYYY-MM-DD": "1990-12-10"})])
    return cics


def fetch(cics, acct_id="00000000001", faults=None):
    first = cics.run("COACTUPC", commarea=commarea(context=0))
    return cics.send("COACTUPC", "CACTUPA", "ENTER", first.commarea, faults, acctsid=acct_id)


def screen_fields(r):
    """Echo every unprotected field back as the user would see it."""
    names = [n[:-1] for n in r.screen.fields if n.endswith("O")]
    skip = {"TRNNAME", "TITLE01", "TITLE02", "CURDATE", "CURTIME", "PGMNAME",
            "INFOMSG", "ERRMSG", "FKEYS", "FKEY05", "FKEY12"}
    return {n.lower(): r.screen[n + "O"] for n in names if n not in skip}


def edit(cics, prev, aid="ENTER", faults=None, **changes):
    fields = {**screen_fields(prev), **changes}
    return cics.send("COACTUPC", "CACTUPA", aid, prev.commarea, faults, **fields)


def test_entry_prompts_for_account(region):
    r = region.run("COACTUPC", commarea=commarea(context=0))
    assert r.screen["INFOMSGO"].strip() == "Enter or update id of account to update"
    assert r.return_transid == "CAUP"


def test_fetch_shows_account_and_customer(region):
    r = fetch(region)
    s = r.screen
    assert s["INFOMSGO"].strip() == "Update account details presented above."
    assert (s["ACSTTUSO"], s["OPNYEARO"], s["OPNMONO"], s["OPNDAYO"]) == ("Y", "2020", "01", "15")
    assert (s["ACSFNAMO"], s["ACSLNAMO"], s["ACSSTTEO"]) == ("Ada", "Lovelace", "TX")
    assert (s["ACTSSN1O"], s["ACTSSN2O"], s["ACTSSN3O"]) == ("123", "45", "6789")


@pytest.mark.parametrize("acct_id,faults,message", [
    ("", [], "No input received"),
    ("00000000000", [], "Account Number if supplied must be a 11 digit Non-Zero Number"),
    ("00000000009", [], "Account:00000000009 not found in Cross ref file."),
    ("00000000001", ["READ ACCTDAT 13"], "Account:00000000001 not found in Acct Master file."),
    ("00000000001", ["READ CUSTDAT 13"], "CustId:000000007 not found in customer master."),
    ("00000000001", ["READ CXACAIX 17"], "File Error: READ"),
])
def test_fetch_errors(region, acct_id, faults, message):
    r = fetch(region, acct_id, faults)
    assert (r.screen["ERRMSGO"] + r.screen["INFOMSGO"]).strip().startswith(message)


def test_change_validate_then_commit(region):
    r1 = edit(region, fetch(region), acsfnam="Augusta", acsttus="N")
    assert r1.screen["INFOMSGO"].strip() == "Changes validated.Press F5 to save"
    r2 = edit(region, r1, "PF5")
    assert r2.screen["INFOMSGO"].strip() == "Changes committed to database"
    assert CUSTOMER.parse(region.records("CUSTDAT")[0])["CUST-FIRST-NAME"] == "Augusta"
    assert ACCOUNT.parse(region.records("ACCTDAT")[0])["ACCT-ACTIVE-STATUS"] == "N"


@pytest.mark.parametrize("changes,message", [
    ({"acsttus": "X"}, "Account Status must be Y or N."),
    ({"acslnam": ""}, "Last Name must be supplied."),
    ({"acsfnam": "Ada1"}, "First Name can have alphabets only."),
    ({"opnmon": "13"}, "Open Date: Month must be a number between 1 and 12."),
    ({"acrdlim": "abc"}, "Credit Limit is not valid"),
    ({"acsstte": "ZZ"}, "State: is not a valid state code"),
    ({"actssn1": "000"}, "SSN: First 3 chars must not be zero."),
    ({"acstfco": "200"}, "FICO Score: should be between 300 and 850"),
    ({"acsph1a": "000"}, "Phone Number 1: Area code cannot be zero"),
    ({"acsttus": ""}, "Account Status must be supplied."),
    ({"acsttus": "*"}, "Account Status must be supplied."),
    ({"opnyear": ""}, "Open Date : Year must be supplied."),
    ({"opnyear": "abcd"}, "Open Date must be 4 digit number."),
    ({"opnmon": ""}, "Open Date : Month must be supplied."),
    ({"opnday": "32"}, "Open Date:day must be a number between 1 and 31."),
    ({"acrdlim": ""}, "Credit Limit must be supplied."),
    ({"acshlim": "x"}, "Cash Credit Limit is not valid"),
    ({"acurbal": ""}, "Current Balance must be supplied."),
    # the 25-byte variable-name buffer truncates "Current Cycle Credit Limit"
    ({"acrcycr": "z"}, "Current Cycle Credit Limi is not valid"),
    ({"acrcydb": ""}, "Current Cycle Debit Limit must be supplied."),
    ({"expyear": ""}, "Expiry Date : Year must be supplied."),
    ({"expmon": "00"}, "Expiry Date: Month must be a number between 1 and 12."),
    ({"expday": ""}, "Expiry Date : Day must be supplied."),
    ({"risyear": ""}, "Reissue Date : Year must be supplied."),
    ({"rismon": "13"}, "Reissue Date: Month must be a number between 1 and 12."),
    ({"risday": "aa"}, "Reissue Date:day must be a number between 1 and 31."),
    ({"actssn1": ""}, "SSN: First 3 chars must be supplied."),
    ({"actssn1": "666"}, "SSN: First 3 chars: should not be 000, 666, or between 900 and 999"),
    ({"actssn1": "9x1"}, "SSN: First 3 chars must be all numeric."),
    ({"actssn2": ""}, "SSN 4th & 5th chars must be supplied."),
    ({"actssn2": "00"}, "SSN 4th & 5th chars must not be zero."),
    ({"actssn3": ""}, "SSN Last 4 chars must be supplied."),
    ({"actssn3": "0000"}, "SSN Last 4 chars must not be zero."),
    ({"dobyear": ""}, "Date of Birth : Year must be supplied."),
    ({"dobmon": "13"}, "Date of Birth: Month must be a number between 1 and 12."),
    ({"dobday": ""}, "Date of Birth : Day must be supplied."),
    ({"dobyear": "2025"}, "Date of Birth:cannot be in the future"),
    ({"acstfco": ""}, "FICO Score must be supplied."),
    ({"acstfco": "7x0"}, "FICO Score must be all numeric."),
    ({"acsfnam": ""}, "First Name must be supplied."),
    ({"acsmnam": "B1"}, "Middle Name can have alphabets only."),
    ({"acsadl1": ""}, "Address Line 1 must be supplied."),
    ({"acsstte": ""}, "State must be supplied."),
    ({"acsstte": "1A"}, "State can have alphabets only."),
    ({"acszipc": ""}, "Zip must be supplied."),
    ({"acszipc": "7870x"}, "Zip must be all numeric."),
    ({"acszipc": "10001"}, "Invalid zip code for state"),
    ({"acscity": ""}, "City must be supplied."),
    ({"acsctry": ""}, "Country must be supplied."),
    ({"acsctry": "U1A"}, "Country can have alphabets only."),
    ({"acsph1a": ""}, "Phone Number 1: Area code must be supplied."),
    ({"acsph1a": "5x2"}, "Phone Number 1: Area code must be A 3 digit number."),
    ({"acsph1b": ""}, "Phone Number 1: Prefix code must be supplied."),
    ({"acsph1b": "5x5"}, "Phone Number 1: Prefix code must be A 3 digit number."),
    ({"acsph1b": "000"}, "Phone Number 1: Prefix code cannot be zero"),
    ({"acsph1c": ""}, "Phone Number 1: Line number code must be supplied."),
    ({"acsph1c": "01x0"}, "Phone Number 1: Line number code must be A 4 digit number."),
    ({"acsph1c": "0000"}, "Phone Number 1: Line number code cannot be zero"),
    ({"acsph2a": "999"}, "Phone Number 2: Not valid North America general purpose area code"),
    ({"acseftc": ""}, "EFT Account Id must be supplied."),
    ({"acseftc": "12345x7890"}, "EFT Account Id must be all numeric."),
    ({"acseftc": "0000000000"}, "EFT Account Id must not be zero."),
    ({"acspflg": ""}, "Primary Card Holder must be supplied."),
    ({"acspflg": "X"}, "Primary Card Holder must be Y or N."),
])
def test_field_validation(region, changes, message):
    r = edit(region, fetch(region), **changes)
    assert r.screen["ERRMSGO"].strip() == message


@pytest.mark.parametrize("fault,message", [
    ("READ ACCTDAT 17", "Could not lock account record for update"),
    ("READ CUSTDAT 17", "Could not lock customer record for update"),
    ("REWRITE ACCTDAT 17", "Update of record failed"),
    ("REWRITE CUSTDAT 17", "Update of record failed"),
])
def test_commit_failures(region, fault, message):
    r1 = edit(region, fetch(region), acsfnam="Augusta", acsttus="N")
    r2 = edit(region, r1, "PF5", faults=[fault])
    assert r2.screen["ERRMSGO"].strip() == message
    # a failed customer rewrite rolls back the account rewrite that preceded it
    assert ACCOUNT.parse(region.records("ACCTDAT")[0])["ACCT-ACTIVE-STATUS"] == "Y"
    assert CUSTOMER.parse(region.records("CUSTDAT")[0])["CUST-FIRST-NAME"] == "Ada"


def test_concurrent_change_detected(region):
    r1 = edit(region, fetch(region), acsfnam="Augusta")
    region.dataset("ACCTDAT", ACCOUNT, [acct(**{"ACCT-CURR-BAL": 999})])
    assert edit(region, r1, "PF5").screen["ERRMSGO"].strip() == \
        "Record changed by some one else. Please review"


def test_keys(region):
    assert edit(region, fetch(region), "PF3").xctl == "COMEN01C"
    r = edit(region, edit(region, fetch(region), acsfnam="Augusta"), "PF12")
    assert r.screen["ACSFNAMO"] == "Ada"


@pytest.mark.parametrize("changes", [
    {"acsmnam": "Byron"}, {"acsadl2": "Apt 2"}, {"acsgovt": ""}, {"aaddgrp": "SILVER"},
    {"acsph1a": "", "acsph1b": "", "acsph1c": ""},
])
def test_optional_fields_accepted(region, changes):
    r = edit(region, fetch(region), **changes)
    assert r.screen["ERRMSGO"].strip() == ""
    assert r.screen["INFOMSGO"].strip() == "Changes validated.Press F5 to save"


def test_all_fields_blank_reports_first_error(region):
    r = fetch(region)
    blank = {name: "" for name in screen_fields(r)}
    r2 = edit(region, r, **{**blank, "acctsid": "00000000001"})
    assert r2.screen["ERRMSGO"].strip() == "Account Status must be supplied."
    assert ACCOUNT.parse(region.records("ACCTDAT")[0])["ACCT-ACTIVE-STATUS"] == "Y"


@pytest.mark.parametrize("fault,info", [
    ("READ ACCTDAT 17", "Update account details presented above."),
    ("READ CUSTDAT 17", "Enter or update id of account to update"),
])
def test_fetch_file_errors(region, fault, info):
    r = fetch(region, faults=[fault])
    assert r.screen["ERRMSGO"].startswith(f"File Error: READ     on {fault.split()[1]}")
    assert r.screen["INFOMSGO"].strip() == info


@pytest.mark.parametrize("fault", [None, "REWRITE ACCTDAT 17"])
def test_enter_after_commit_or_failure_starts_over(region, fault):
    r1 = edit(region, fetch(region), acsfnam="Augusta")
    r2 = edit(region, r1, "PF5", faults=[fault] if fault else None)
    r3 = edit(region, r2)
    assert r3.screen["INFOMSGO"].strip() == "Enter or update id of account to update"
    assert r3.screen["ACSFNAMO"].strip() == ""
    assert r3.screen["ACCTSIDA"] == "\xc1"  # DFHBMFSE
    assert CUSTOMER.parse(region.records("CUSTDAT")[0])["CUST-FIRST-NAME"] == \
        ("Ada" if fault else "Augusta")
    r4 = region.send("COACTUPC", "CACTUPA", "ENTER", r3.commarea, acctsid="00000000001")
    assert r4.screen["INFOMSGO"].strip() == "Update account details presented above."


def test_concurrent_customer_change_detected(region):
    r1 = edit(region, fetch(region), acsfnam="Augusta", acsttus="N")
    cust = CUSTOMER.parse(region.records("CUSTDAT")[0])
    region.dataset("CUSTDAT", CUSTOMER, [CUSTOMER.build(**{**cust, "CUST-LAST-NAME": "Byron"})])
    assert edit(region, r1, "PF5", acsttus="N").screen["ERRMSGO"].strip() == \
        "Record changed by some one else. Please review"
    saved = CUSTOMER.parse(region.records("CUSTDAT")[0])
    assert (saved["CUST-FIRST-NAME"], saved["CUST-LAST-NAME"]) == ("Ada", "Byron")
    assert ACCOUNT.parse(region.records("ACCTDAT")[0])["ACCT-ACTIVE-STATUS"] == "Y"


def test_entry_without_commarea(region):
    r = region.run("COACTUPC")
    assert r.screen["INFOMSGO"].strip() == "Enter or update id of account to update"


def test_pf3_without_caller_returns_to_menu(region):
    r = region.send("COACTUPC", "CACTUPA", "PF3",
                    commarea(context=1, from_program="", from_tranid=""))
    assert r.xctl == "COMEN01C"


def test_pf12_before_fetch_is_treated_as_enter(region):
    first = region.run("COACTUPC", commarea=commarea(context=0))
    r = region.send("COACTUPC", "CACTUPA", "PF12", first.commarea)
    assert r.screen["ERRMSGO"].strip() == "No input received"
