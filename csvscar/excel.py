"""A deterministic model of what Excel does to a CSV opened by double-click.

This is a simulation of documented behaviour, not Excel itself:

* numeric-looking text becomes a number: leading zeros and a leading ``+``
  disappear, trailing decimal zeros are dropped;
* numbers keep 15 significant digits; later digits become zeros;
* the General format shows numbers of 12 or more digits in scientific
  notation, and "Save as CSV" writes the displayed text;
* month/day-looking text (``3-4``, ``1/2``, ``SEPT2``) becomes a date shown
  as ``d-mmm``; ISO dates are re-displayed as ``m/d/yyyy`` (US locale);
* a UTF-8 file without a byte-order mark is read as Windows-1252.

Use it to test a pipeline against Excel-style damage without Excel.
"""
from __future__ import annotations

import calendar
import re
from decimal import ROUND_DOWN, Decimal

from .encoding import decode_cp1252

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
_NUM = re.compile(r"^\s*[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?\s*$")
_MD = re.compile(r"^(\d{1,2})[-/](\d{1,2})$")
_MDY = re.compile(r"^(\d{1,2})[-/](\d{1,2})[-/](\d{4})$")
_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_MONTH_WORD = re.compile(r"^([A-Za-z]{3,9})[- ]?(\d{1,2})$")
_FULL_MONTHS = [m.lower() for m in calendar.month_name[1:]]


def _valid(year: int, month: int, day: int) -> bool:
    return 1 <= month <= 12 and 1 <= day <= calendar.monthrange(year, month)[1]


def _month_from_word(word: str) -> int | None:
    w = word.lower()
    for i, full in enumerate(_FULL_MONTHS):
        if len(w) >= 3 and full.startswith(w):
            return i + 1
    return None


def general_display(value: Decimal) -> str:
    """Render a number the way Excel's General format writes it to CSV."""
    if value == value.to_integral_value():
        digits = len(str(abs(int(value))))
        if digits >= 12:
            mant, exp = f"{value:.5E}".split("E")
            mant = mant.rstrip("0").rstrip(".")
            sign = "-" if exp.startswith("-") else "+"
            return f"{mant}E{sign}{abs(int(exp)):02d}"
        return str(int(value))
    text = format(value.normalize(), "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def to_excel_number(text: str) -> Decimal:
    """Parse numeric text and keep 15 significant digits (truncating)."""
    value = Decimal(text.strip())
    if value == 0:
        return Decimal(0)
    exp = value.adjusted()
    if exp >= 15 or len(value.as_tuple().digits) > 15:
        quantum = Decimal(1).scaleb(exp - 14)
        value = value.quantize(quantum, rounding=ROUND_DOWN)
        if value == value.to_integral_value():
            value = Decimal(int(value))
    return value


def coerce_cell(text: str, *, year: int = 2026, number_format: bool = False) -> str:
    """Return the text Excel would save for one CSV cell."""
    s = text.strip()
    if not s:
        return text
    if _NUM.match(s):
        value = to_excel_number(s)
        if number_format and value == value.to_integral_value():
            return str(int(value))
        return general_display(value)
    m = _MD.match(s)
    if m and _valid(year, int(m.group(1)), int(m.group(2))):
        return f"{int(m.group(2))}-{MONTHS[int(m.group(1)) - 1]}"
    m = _MONTH_WORD.match(s)
    if m:
        month = _month_from_word(m.group(1))
        if month and _valid(year, month, int(m.group(2))):
            return f"{int(m.group(2))}-{MONTHS[month - 1]}"
    m = _MDY.match(s)
    if m and _valid(int(m.group(3)), int(m.group(1)), int(m.group(2))):
        return f"{int(m.group(1))}/{int(m.group(2))}/{m.group(3)}"
    m = _ISO.match(s)
    if m and _valid(int(m.group(1)), int(m.group(2)), int(m.group(3))):
        return f"{int(m.group(2))}/{int(m.group(3))}/{m.group(1)}"
    return text


def simulate_bytes(data: bytes) -> str:
    """Decode file bytes the way Excel does when opening a CSV by double-click."""
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8")
    return decode_cp1252(data)


def roundtrip(header: list[str], rows: list[list[str]], *, year: int = 2026,
              number_format_cols: set[str] | None = None) -> list[list[str]]:
    """Apply :func:`coerce_cell` to every cell. Header cells are left as text.

    ``number_format_cols`` names columns the user re-formatted as *Number*
    (0 decimals) before saving, the usual attempt to "fix" scientific
    notation. Those columns are written in full, with digits past the
    15th already turned into zeros.
    """
    cols = number_format_cols or set()
    flags = [h in cols for h in header]
    return [[coerce_cell(v, year=year, number_format=flags[j] if j < len(flags) else False)
             for j, v in enumerate(r)] for r in rows]
