"""COBOL data semantics the port depends on: fixed-width storage, zoned decimals,
numeric/alphanumeric MOVE rules, edited pictures and the NUMVAL intrinsics.

Records keep the exact bytes a COBOL program would see (as latin-1 text) so that
quirks such as an unpadded key being moved into a ``PIC 9`` field survive the port.
Money is always ``Decimal``; nothing in this module touches ``float``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal

LOW = "\x00"
HIGH = "\xff"
_POS = "{ABCDEFGHI"
_NEG = "}JKLMNOPQR"


def is_blank(text: str) -> bool:
    """``X = SPACES OR LOW-VALUES``."""
    return text == " " * len(text) or text == LOW * len(text)


def is_numeric(text: str) -> bool:
    """The NUMERIC class test on an alphanumeric item."""
    return bool(text) and all("0" <= c <= "9" for c in text)


def trunc(value: Decimal, scale: int) -> Decimal:
    """Store into a field with ``scale`` decimals without ROUNDED: truncate toward zero."""
    return value.quantize(Decimal(1).scaleb(-scale), rounding=ROUND_DOWN)


def fit(value: Decimal, length: int, scale: int = 0, signed: bool = True) -> Decimal:
    """COBOL numeric MOVE/COMPUTE store: drop excess decimals and high-order digits."""
    value = trunc(Decimal(value), scale)
    units = int(value.scaleb(scale))
    sign = -1 if units < 0 and signed else 1
    units = abs(units) % (10**length)
    return Decimal(sign * units).scaleb(-scale)


def encode_zoned(value: Decimal, length: int, scale: int = 0, signed: bool = True) -> str:
    value = fit(value, length, scale, signed)
    units = int(value.scaleb(scale))
    digits = str(abs(units)).rjust(length, "0")
    if not signed:
        return digits
    return digits[:-1] + (_NEG if units < 0 else _POS)[int(digits[-1])]


def decode_zoned(text: str, scale: int = 0) -> Decimal:
    last, sign = text[-1], 1
    if last in _POS:
        last = str(_POS.index(last))
    elif last in _NEG:
        last, sign = str(_NEG.index(last)), -1
    digits = "".join(c if "0" <= c <= "9" else "0" for c in text[:-1] + last)
    return Decimal(sign * int(digits or "0")).scaleb(-scale)


def check_numval(text: str, currency: bool = False) -> int:
    """FUNCTION TEST-NUMVAL / TEST-NUMVAL-C: 0 when valid, else the 1-based offending position.

    Statement-for-statement port of cob_check_numval (GnuCOBOL 3.1.2 libcob/intrinsic.c)
    with the default '$' currency sign and '.' decimal point.
    """
    size = len(text)
    if not size:
        return 1
    plus_minus = dec_seen = space_seen = False
    digits, n = 0, 0
    while n < size:
        c = text[n]
        if "0" <= c <= "9" or c == ".":
            break
        if c == " ":
            n += 1
            continue
        if c in "+-":
            if plus_minus:
                return n + 1
            plus_minus = True
            n += 1
            continue
        if currency and c == "$" and n < size - 1:
            n += 1
            continue
        return n + 1
    if n == size:
        return n + 1
    while n < size:
        c = text[n]
        if "0" <= c <= "9":
            digits += 1
            if digits > 38 or space_seen:
                return n + 1
        elif c in ",.":
            if dec_seen or space_seen:
                return n + 1
            if c == ".":
                dec_seen = True
            elif not currency:
                return n + 1
        elif c == " ":
            space_seen = True
        elif c in "+-":
            if plus_minus:
                return n + 1
            plus_minus = True
        elif c in "CD":
            if plus_minus:
                return n + 1
            if n < size - 1 and text[n + 1] == ("R" if c == "C" else "B"):
                plus_minus = True
                n += 2
                continue
            return n + 2
        else:
            return n + 1
        n += 1
    return 0 if digits else n + 1


def numval(text: str, currency: bool = False) -> Decimal:
    """FUNCTION NUMVAL / NUMVAL-C: port of GnuCOBOL 3.1.2 numval(); invalid input yields 0."""
    if check_numval(text, currency):
        return Decimal(0)
    size, digits, scale, sign, point = len(text), [], 0, False, False
    for i, c in enumerate(text):
        if i + 2 < size and text[i : i + 2] in ("CR", "DB"):
            sign = True
            break
        if c in " +" or (currency and c == "$"):
            continue
        if c == "-":
            sign = True
        elif c == ".":
            point = True
        elif "0" <= c <= "9":
            scale += point
            digits.append(c)
    value = Decimal(int("".join(digits) or "0")).scaleb(-scale)
    return -value if sign and value else value


def numdisp(text: str) -> int:
    """Value an unsigned DISPLAY item has in a comparison (cob_cmp_numdisp): each byte
    contributes ``byte - '0'``, so spaces and LOW-VALUES give the odd values COBOL sees."""
    value = 0
    for c in text:
        value = value * 10 + ord(c) - 48
    return value


def display_int(text: str) -> int:
    """Value an unsigned integer DISPLAY item has in arithmetic (cob_decimal_set_display),
    including GnuCOBOL's unsigned 64-bit wrap-around on non-digit bytes."""
    if text[:1] == HIGH:
        return 10 ** len(text)
    if text[:1] == LOW:
        return -(10 ** len(text))
    i = 0
    while len(text) - i > 1 and ord(text[i]) & 0x0F == 0:
        i += 1
    value = 0
    for c in text[i:]:
        value = ((value * 10 if value else 0) + ord(c) - 48) % 2**64
    return value


def _expand(picture: str) -> str:
    return re.sub(r"(.)\((\d+)\)", lambda m: m[1] * int(m[2]), picture.upper())


def edit(value: Decimal, picture: str) -> str:
    """MOVE a number to a numeric-edited item (9, Z, comma, point, fixed +/-)."""
    pic = _expand(picture)
    point = pic.find(".")
    scale = sum(c in "9Z" for c in pic[point:]) if point >= 0 else 0
    ndigits = sum(c in "9Z" for c in pic)
    value = fit(Decimal(value), ndigits, scale)
    negative = value < 0
    digits = str(abs(int(value.scaleb(scale)))).rjust(ndigits, "0")
    out, di, significant = [], 0, False
    for c in pic:
        if c in "9Z":
            d = digits[di]
            di += 1
            if c == "9" or d != "0" or significant:
                significant = True
                out.append(d)
            else:
                out.append(" ")
        elif c == ",":
            out.append("," if significant else " ")
        elif c == ".":
            significant = True
            out.append(".")
        elif c == "+":
            out.append("-" if negative else "+")
        elif c == "-":
            out.append("-" if negative else " ")
        else:
            out.append(c)
    return "".join(out)


@dataclass(frozen=True)
class F:
    """One elementary or group item of a record layout.

    ``kind`` is ``X`` (alphanumeric), ``9`` (unsigned zoned), ``S9`` (signed zoned) or
    ``G`` (group, treated as alphanumeric over its children).
    """

    name: str
    kind: str
    length: int
    scale: int = 0
    value: object = None
    redefines: str | None = None
    children: tuple[F, ...] = ()


def X(name: str, length: int, value: object = None, redefines: str | None = None) -> F:
    return F(name, "X", length, value=value, redefines=redefines)


def N(
    name: str, length: int, scale: int = 0, value: object = None, redefines: str | None = None
) -> F:
    return F(name, "9", length, scale, value, redefines)


def S(
    name: str, length: int, scale: int = 0, value: object = None, redefines: str | None = None
) -> F:
    return F(name, "S9", length, scale, value, redefines)


def G(name: str, *children: F, redefines: str | None = None) -> F:
    return F(
        name,
        "G",
        sum(c.length for c in children if c.redefines is None),
        redefines=redefines,
        children=children,
    )


class Layout:
    """Offsets of every item in a COBOL record, including groups and REDEFINES."""

    def __init__(self, name: str, *fields: F):
        self.name = name
        self.items: dict[str, tuple[int, F]] = {}
        self.order: list[str] = []
        self.length = self._place(fields, 0)

    def _place(self, fields: tuple[F, ...], off: int) -> int:
        for f in fields:
            start = self.items[f.redefines][0] if f.redefines else off
            if f.name != "FILLER":
                self.items[f.name] = (start, f)
                self.order.append(f.name)
            if f.children:
                self._place(f.children, start)
            if not f.redefines:
                off = start + f.length
        return off

    def initial(self) -> str:
        """Working storage after program load: VALUE clauses, else spaces / zeros."""
        buf = [" "] * self.length
        self._init(buf, self._roots(), 0)
        return "".join(buf)

    def _roots(self) -> list[F]:
        names: set[str] = set()
        for _, f in self.items.values():
            names.update(c.name for c in f.children)
        return [f for n, (_, f) in self.items.items() if n not in names]

    def _init(self, buf: list[str], fields, off: int) -> None:
        for f in fields:
            if f.redefines:
                continue
            if f.children:
                self._init(
                    buf,
                    f.children,
                    self.items.get(f.name, (off,))[0] if f.name in self.items else off,
                )
            else:
                text = _initial_text(f)
                start = self.items[f.name][0] if f.name in self.items else off
                buf[start : start + f.length] = list(text)
            off += f.length

    def wrap(self, raw: str | None = None) -> Rec:
        return Rec(self, self.initial() if raw is None else raw.ljust(self.length)[: self.length])


def _initial_text(f: F) -> str:
    if f.value is None:
        return (
            " " * f.length
            if f.kind in ("X", "G")
            else encode_zoned(Decimal(0), f.length, f.scale, f.kind == "S9")
        )
    if f.kind in ("X", "G"):
        v = str(f.value)
        return (v * f.length)[: f.length] if v in (LOW, HIGH) else v.ljust(f.length)[: f.length]
    return encode_zoned(Decimal(str(f.value)), f.length, f.scale, f.kind == "S9")


class Rec:
    """A record buffer addressed by COBOL data names."""

    __slots__ = ("layout", "raw")

    def __init__(self, layout: Layout, raw: str):
        self.layout = layout
        self.raw = raw

    def _span(self, name: str) -> tuple[int, F]:
        try:
            return self.layout.items[name]
        except KeyError:
            raise KeyError(f"{self.layout.name}: no item {name}") from None

    def __getitem__(self, name: str) -> str:
        off, f = self._span(name)
        return self.raw[off : off + f.length]

    def num(self, name: str) -> Decimal:
        off, f = self._span(name)
        return decode_zoned(self.raw[off : off + f.length], f.scale)

    def put(self, name: str, text: str) -> None:
        off, f = self._span(name)
        self.raw = self.raw[:off] + text + self.raw[off + f.length :]

    def __setitem__(self, name: str, value) -> None:
        """MOVE ``value`` to ``name`` following the COBOL MOVE category rules."""
        off, f = self._span(name)
        if isinstance(value, (int, Decimal)) and not isinstance(value, bool):
            if f.kind in ("9", "S9"):
                text = encode_zoned(Decimal(value), f.length, f.scale, f.kind == "S9")
            else:
                text = str(value).ljust(f.length)[: f.length]
        else:
            value = str(value)
            if value in (LOW, HIGH, " "):
                text = value * f.length
            elif f.kind in ("9", "S9") and f.scale == 0:
                text = value[-f.length :].rjust(f.length, "0")
            else:
                text = value.ljust(f.length)[: f.length]
        self.raw = self.raw[:off] + text + self.raw[off + f.length :]

    def initialize(self, name: str | None = None) -> None:
        """INITIALIZE: alphanumerics to spaces, numerics to zero, FILLER untouched."""
        names = [name] if name else [n for n in self.layout.order]
        for n in names:
            off, f = self._span(n)
            for leaf in _leaves(f):
                if leaf.name == "FILLER" or leaf.redefines:
                    continue
                self[leaf.name] = Decimal(0) if leaf.kind in ("9", "S9") else " "

    def copy(self) -> Rec:
        return Rec(self.layout, self.raw)


def _leaves(f: F):
    if not f.children:
        yield f
        return
    for c in f.children:
        if not c.redefines:
            yield from _leaves(c)


def move_to_numeric(text: str, length: int, scale: int = 0, signed: bool = False) -> str:
    """MOVE alphanumeric TO PIC [S]9(n)[V9(s)] DISPLAY, as GnuCOBOL 3.x does it.

    Digits are right-aligned on the integer part; spaces are skipped; a second decimal
    point ends the move; any other character inside the copied window zero-fills the
    whole receiving field. Leading digits beyond the integer size are dropped.
    """
    size = length - scale
    s, i, e = text, 0, len(text)
    while i < e and s[i].isspace():
        i += 1
    neg = False
    if i < e and s[i] in "+-":
        neg = s[i] == "-"
        i += 1
    point = s.find(".", i)
    count = sum(c.isdigit() for c in s[i : point if point >= 0 else e])
    out = ["0"] * length
    o = size - count if count < size else 0
    while count > size:
        count -= 1
        while i < e and not s[i].isdigit():
            i += 1
        i += 1
    points = 0
    while i < e and o < length:
        c = s[i]
        if c.isdigit():
            out[o] = c
            o += 1
        elif c == ".":
            points += 1
            if points > 1:
                return encode_zoned(Decimal(0), length, scale, signed) if signed else "0" * length
            o = max(o, size)
        elif not c.isspace():
            return encode_zoned(Decimal(0), length, scale, signed) if signed else "0" * length
        i += 1
    value = Decimal("".join(out)).scaleb(-scale)
    if not signed:
        return "".join(out)
    return encode_zoned(-value if neg else value, length, scale, signed)
