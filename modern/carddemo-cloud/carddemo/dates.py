"""CEEDAYS (Language Environment) as CSUTLDTC calls it: validate a date against a picture
string and return the feedback condition as (severity, message number)."""

from __future__ import annotations

import calendar

VALID = (0, 0)
INSUFFICIENT, BAD_DATE_VALUE, UNSUPP_RANGE = (3, 2507), (3, 2508), (3, 2513)
INVALID_MONTH, BAD_PIC_STRING, NON_NUMERIC = (3, 2517), (3, 2518), (3, 2520)
BY_NAME = {
    "VALID": VALID,
    "INSUFFICIENT": INSUFFICIENT,
    "BAD-DATE-VALUE": BAD_DATE_VALUE,
    "INVALID-ERA": (3, 2509),
    "UNSUPP-RANGE": UNSUPP_RANGE,
    "INVALID-MONTH": INVALID_MONTH,
    "BAD-PIC-STRING": BAD_PIC_STRING,
    "NON-NUMERIC": NON_NUMERIC,
    "YEAR-IN-ERA-0": (3, 2521),
}


def ceedays(date: str, picture: str) -> tuple[int, int]:
    pic = picture.strip()
    if pic == "YYYY-MM-DD":
        y, m, d, seps = date[0:4], date[5:7], date[8:10], date[4:5] + date[7:8]
    elif pic == "YYYYMMDD":
        y, m, d, seps = date[0:4], date[4:6], date[6:8], "--"
    else:
        return BAD_PIC_STRING
    if not date.strip():
        return INSUFFICIENT
    if not (y + m + d).isdigit() or seps != "--":
        return NON_NUMERIC
    year, month, day = int(y), int(m), int(d)
    if not 1 <= month <= 12:
        return INVALID_MONTH
    if year < 1582:
        return UNSUPP_RANGE
    if not 1 <= day <= calendar.monthrange(year, month)[1]:
        return BAD_DATE_VALUE
    return VALID


def csutldtc(ceedays_fn, date: str, picture: str = "YYYY-MM-DD") -> tuple[str, str]:
    """CSUTLDTC: returns (CSUTLDTC-RESULT-SEV-CD, CSUTLDTC-RESULT-MSG-NUM) as 4 digits."""
    sev, msg = ceedays_fn(date, picture)
    return f"{sev:04d}", f"{msg:04d}"
