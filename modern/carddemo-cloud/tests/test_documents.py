"""Document mapping must round-trip every record byte for byte (ruling D-STO-01)."""

from carddemo.cobol import LOW
from carddemo.copybooks import CARD, datasets


def test_clean_record_has_no_raw_overrides():
    ds = datasets()["CARDDAT"]
    raw = "4000000000000001" + "00000000002" + "123" + "TEST CARDHOLDER".ljust(50) + "2031-11-30Y"
    doc = ds.to_doc(CARD.wrap(raw))
    assert "_raw" not in doc and doc["card_cvv_cd"] == 123
    assert ds.from_doc(doc) == CARD.wrap(raw).raw


def test_invalid_numeric_and_filler_bytes_round_trip():
    ds = datasets()["CARDDAT"]
    raw = (
        "4000000000000001"
        + "00000000002"
        + "   "
        + "TEST CARDHOLDER".ljust(50)
        + "2031-11-30N"
        + LOW * 59
    )
    doc = ds.to_doc(CARD.wrap(raw))
    assert doc["_raw"] == {"CARD-CVV-CD": "   ", "FILLER@91": LOW * 59}
    assert ds.from_doc(doc) == raw
