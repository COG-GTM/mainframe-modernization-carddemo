"""COCRDUPC: card update (CCUP) - fetch, validate, confirm with PF5, optimistic locking."""
import pytest

from harness.cics import commarea
from harness.records import CARD

NUM = "4111111111111111"


@pytest.fixture
def region(cics):
    cics.dataset("CARDDAT", CARD, [CARD.build(**{
        "CARD-NUM": NUM, "CARD-ACCT-ID": 1, "CARD-CVV-CD": 123,
        "CARD-EMBOSSED-NAME": "ADA LOVELACE", "CARD-EXPIRAION-DATE": "2027-05-31",
        "CARD-ACTIVE-STATUS": "Y"})])
    return cics


def from_list(cics, faults=None):
    return cics.run("COCRDUPC", faults=faults, commarea=commarea(
        context=0, from_program="COCRDLIC", from_tranid="CCLI",
        **{"CDEMO-ACCT-ID": 1, "CDEMO-CARD-NUM": NUM, "CDEMO-LAST-MAPSET": "COCRDLI"}))


def edit(cics, prev, aid="ENTER", faults=None, **changes):
    fields = dict(acctsid="00000000001", cardsid=NUM, crdname="ADA LOVELACE", crdstcd="Y",
                  expmon="05", expyear="2027", expday="31")
    fields.update(changes)
    return cics.send("COCRDUPC", "CCRDUPA", aid, prev.commarea, faults, **fields)


def card(cics):
    return CARD.parse(cics.records("CARDDAT")[0])


def test_entry_from_list_shows_card(region):
    r = from_list(region)
    s = r.screen
    assert (s["CRDNAMEO"], s["CRDSTCDO"], s["EXPMONO"], s["EXPYEARO"]) == \
        ("ADA LOVELACE", "Y", "05", "2027")
    assert s["INFOMSGO"].strip() == "Details of selected card shown above"
    assert r.return_transid == "CCUP"


def test_update_validate_then_commit(region):
    r1 = edit(region, from_list(region), crdname="ADA KING", crdstcd="N", expyear="2028")
    assert r1.screen["ERRMSGO"].strip() == ""
    r2 = edit(region, r1, "PF5", crdname="ADA KING", crdstcd="N", expyear="2028")
    assert r2.screen["INFOMSGO"].strip() == "Changes committed to database"
    c = card(region)
    assert (c["CARD-EMBOSSED-NAME"], c["CARD-ACTIVE-STATUS"]) == ("ADA KING", "N")
    assert c["CARD-EXPIRAION-DATE"].startswith("2028-05")


def test_no_change_detected(region):
    r = edit(region, from_list(region))
    assert r.screen["ERRMSGO"].strip() == "No change detected with respect to values fetched."


@pytest.mark.parametrize("changes,message", [
    ({"crdname": ""}, "Card name not provided"),
    ({"crdname": "ADA 1"}, "Card name can only contain alphabets and spaces"),
    ({"crdstcd": "X"}, "Card Active Status must be Y or N"),
    ({"expmon": "13"}, "Card expiry month must be between 1 and 12"),
    ({"expyear": "1900"}, "Invalid card expiry year"),
])
def test_validation(region, changes, message):
    assert edit(region, from_list(region), **changes).screen["ERRMSGO"].strip() == message


@pytest.mark.parametrize("fault,message", [
    ("READ CARDDAT 17", "Could not lock record for update"),
    ("REWRITE CARDDAT 17", "Update of record failed"),
])
def test_commit_failures(region, fault, message):
    r1 = edit(region, from_list(region), crdname="ADA KING")
    r2 = edit(region, r1, "PF5", faults=[fault], crdname="ADA KING")
    assert r2.screen["ERRMSGO"].strip() == message
    assert card(region)["CARD-EMBOSSED-NAME"] == "ADA LOVELACE"


def test_concurrent_change_detected(region):
    r1 = edit(region, from_list(region), crdname="ADA KING")
    region.dataset("CARDDAT", CARD, [CARD.build(**{
        "CARD-NUM": NUM, "CARD-ACCT-ID": 1, "CARD-CVV-CD": 123, "CARD-EMBOSSED-NAME": "SOMEONE",
        "CARD-EXPIRAION-DATE": "2027-05-31", "CARD-ACTIVE-STATUS": "Y"})])
    r2 = edit(region, r1, "PF5", crdname="ADA KING")
    assert r2.screen["ERRMSGO"].strip() == "Record changed by some one else. Please review"
    assert card(region)["CARD-EMBOSSED-NAME"] == "SOMEONE"


def test_fresh_search_errors(region):
    r = region.send("COCRDUPC", "CCRDUPA", "ENTER", commarea(context=1), acctsid="00000000001",
                    cardsid="4" * 16)
    msgs = r.screen["ERRMSGO"] + r.screen["INFOMSGO"]
    assert msgs.strip()
    r = from_list(region, faults=["READ CARDDAT 17"])
    assert r.screen["ERRMSGO"].startswith("File Error")


def test_keys(region):
    assert from_list(region).return_transid == "CCUP"
    r = edit(region, from_list(region), "PF3")
    assert r.xctl == "COCRDLIC"
    r = edit(region, edit(region, from_list(region), crdname="ADA KING"), "PF12")
    assert r.screen["CRDNAMEO"] == "ADA LOVELACE"


def test_invalid_key_is_treated_as_enter(region):
    assert edit(region, from_list(region), "PF7").screen["CRDNAMEO"] == "ADA LOVELACE"


def test_pf3_without_caller_returns_to_main_menu(region):
    r = region.send("COCRDUPC", "CCRDUPA", "PF3", commarea(context=1, from_program="",
                                                           from_tranid=""))
    assert r.xctl == "COMEN01C" and r.common()["CDEMO-FROM-PROGRAM"] == "COCRDUPC"


@pytest.mark.parametrize("ca", [commarea(context=0), None])
def test_entry_from_menu_or_without_commarea_prompts_for_keys(region, ca):
    r = region.run("COCRDUPC", commarea=ca)
    assert r.screen["INFOMSGO"].strip() == "Please enter Account and Card Number"
    assert (r.screen["ACCTSIDO"].strip(), r.screen["CARDSIDO"].strip()) == ("", "")
    assert r.return_transid == "CCUP"


@pytest.mark.parametrize("acct,card_num,message", [
    ("", NUM, "Account number not provided"),
    ("ABC", NUM, "ACCOUNT FILTER,IF SUPPLIED MUST BE A 11 DIGIT NUMBER"),
    ("00000000001", "", "Card number not provided"),
    ("00000000001", "41X1", "CARD ID FILTER,IF SUPPLIED MUST BE A 16 DIGIT NUMBER"),
    ("", "", "No input received"),
    ("*", "*", "No input received"),
])
def test_search_key_errors(region, acct, card_num, message):
    first = region.run("COCRDUPC", commarea=commarea(context=0))
    r = region.send("COCRDUPC", "CCRDUPA", "ENTER", first.commarea, acctsid=acct, cardsid=card_num)
    assert r.screen["ERRMSGO"].strip() == message
    assert r.screen["INFOMSGO"].strip() == "Please enter Account and Card Number"
    # blank keys are flagged with '*' on the redisplayed screen
    assert r.screen["ACCTSIDO"].strip() == (acct or "*")
    assert r.screen["CARDSIDO"].strip() == (card_num or "*")


def from_menu_search(cics):
    first = cics.run("COCRDUPC", commarea=commarea(context=0))
    return cics.send("COCRDUPC", "CCRDUPA", "ENTER", first.commarea,
                     acctsid="00000000001", cardsid=NUM)


def test_search_from_menu_fetches_card(region):
    r = from_menu_search(region)
    assert r.screen["INFOMSGO"].strip() == "Details of selected card shown above"
    assert r.screen["CRDNAMEO"] == "ADA LOVELACE"


@pytest.mark.parametrize("changes,message", [
    ({"crdstcd": ""}, "Card Active Status must be Y or N"),
    ({"crdstcd": "*"}, "Card Active Status must be Y or N"),
    ({"expmon": ""}, "Card expiry month must be between 1 and 12"),
    ({"expyear": ""}, "Invalid card expiry year"),
])
def test_blank_detail_fields(region, changes, message):
    r = edit(region, from_list(region), **changes)
    assert r.screen["ERRMSGO"].strip() == message
    assert r.screen["INFOMSGO"].strip() == "Update card details presented above."


@pytest.mark.parametrize("fault", [None, "REWRITE CARDDAT 17", "READ CARDDAT 17"])
def test_enter_after_commit_or_failure_returns_to_card_list(region, fault):
    r1 = edit(region, from_list(region), crdname="ADA KING")
    r2 = edit(region, r1, "PF5", faults=[fault] if fault else None, crdname="ADA KING")
    r3 = edit(region, r2, crdname="ADA KING")
    assert r3.xctl == "COCRDLIC"
    assert card(region)["CARD-EMBOSSED-NAME"] == ("ADA LOVELACE" if fault else "ADA KING")
    lst = region.run("COCRDLIC", commarea=r3.commarea)
    assert (lst.screen["ACCTSIDO"].strip(), lst.screen["CARDSIDO"].strip()) == ("", "")
    assert lst.screen["CRDNUM1O"] == NUM


@pytest.mark.parametrize("fault", [None, "REWRITE CARDDAT 17"])
def test_enter_after_commit_or_failure_from_menu_search_prompts_again(region, fault):
    r1 = edit(region, from_menu_search(region), crdname="ADA KING")
    r2 = edit(region, r1, "PF5", faults=[fault] if fault else None, crdname="ADA KING")
    r3 = edit(region, r2, crdname="ADA KING")
    assert r3.xctl is None
    assert r3.screen["INFOMSGO"].strip() == "Please enter Account and Card Number"
    assert r3.screen["CRDNAMEO"].strip() == ""
    assert (r3.screen["ACCTSIDA"], r3.screen["CARDSIDA"]) == ("\xc1", "\xc1")  # DFHBMFSE
    assert card(region)["CARD-EMBOSSED-NAME"] == ("ADA LOVELACE" if fault else "ADA KING")
    r4 = region.send("COCRDUPC", "CCRDUPA", "ENTER", r3.commarea,
                     acctsid="00000000001", cardsid=NUM)
    assert r4.screen["INFOMSGO"].strip() == "Details of selected card shown above"
