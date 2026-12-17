"""Find cells that carry the marks of a spreadsheet round-trip.

The scanner looks at each column as a whole: what most values look like
decides what an outlier means. A ``2.0261121E+017`` in a column of 13-digit
numbers is a destroyed identifier; ``07/01/26`` in a column of ``12/3``,
``15/2`` and ``B-17`` is a house number that became a date.
"""
from __future__ import annotations

import re
import statistics
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from .encoding import Table, fix_mojibake
from .excel import MONTHS

LOST, FIXABLE, INFERRED, SUSPECT, INFO = "lost", "fixable", "inferred", "suspect", "info"
SEVERITY_ORDER = [LOST, FIXABLE, INFERRED, SUSPECT, INFO]

SCI = re.compile(r"^([+-]?)(\d)(?:\.(\d+))?[eE]([+-]?)(\d{1,3})$")
INT = re.compile(r"^\d+$")
PLUS_INT = re.compile(r"^\+\d{6,}$")
FLOAT_SUFFIX = re.compile(r"^(\d+)\.0+$")
DECIMAL = re.compile(r"^-?\d+\.\d+$")
DMON = re.compile(r"^(\d{1,2})-(" + "|".join(MONTHS) + r")$")
MMDDYY = re.compile(r"^(\d{2})/(\d{2})/(\d{2})$")
MDYYYY = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PAIR = re.compile(r"^(\d{1,2})([-/])(\d{1,2})$")

ID_HINT = re.compile(r"(^|_|\b)(id|no|num|number|ref|reference|cnic|nic|ssn|phone|mobile|cell|"
                     r"whatsapp|contact|msisdn|imei|iban|account|acct|card|tracking|awb|"
                     r"barcode|ean|upc|gtin|zip|postal|postcode|pin|code)($|_|\b)", re.I)
PHONE_HINT = re.compile(r"phone|mobile|cell|whatsapp|contact|msisdn|tel", re.I)
PK_MOBILE_STRIPPED = re.compile(r"^3[0-4]\d{8}$")
PK_INTL_STRIPPED = re.compile(r"^923[0-4]\d{8}$")
EXCEL_EPOCH = date(1899, 12, 30)


@dataclass
class Finding:
    row: int                 # 1-based data row (header excluded)
    column: str
    kind: str
    severity: str
    value: str
    suggestion: str | None = None
    note: str = ""


@dataclass
class ColumnProfile:
    name: str
    kind: str
    non_empty: int
    findings: Counter = field(default_factory=Counter)


@dataclass
class Report:
    path: str
    rows: int
    encoding: str
    columns: list[ColumnProfile]
    findings: list[Finding]
    collisions: dict[str, dict] = field(default_factory=dict)
    signature: Counter = field(default_factory=Counter)
    notes: list[str] = field(default_factory=list)

    def by_severity(self) -> Counter:
        return Counter(f.severity for f in self.findings)

    def to_dict(self) -> dict:
        return {
            "path": self.path, "rows": self.rows, "encoding": self.encoding,
            "notes": self.notes,
            "summary": dict(self.by_severity()),
            "signature": dict(self.signature),
            "columns": [{"name": c.name, "kind": c.kind, "non_empty": c.non_empty,
                         "findings": dict(c.findings)} for c in self.columns],
            "collisions": self.collisions,
            "findings": [asdict(f) for f in self.findings],
        }


def sci_digits(value: str) -> tuple[str, int] | None:
    """Return (surviving significant digits, total integer digits) for E-notation."""
    m = SCI.match(value)
    if not m or m.group(4) == "-":
        return None
    digits = m.group(2) + (m.group(3) or "")
    return digits.rstrip("0") or "0", int(m.group(5)) + 1


def _classify(header: str, vals: list[str]) -> str:
    n = len(vals)
    if n == 0:
        return "empty"
    ints = sum(1 for v in vals if INT.match(v) or PLUS_INT.match(v))
    sci = sum(1 for v in vals if sci_digits(v))
    fsuf = sum(1 for v in vals if FLOAT_SUFFIX.match(v))
    dec = sum(1 for v in vals if DECIMAL.match(v) and not FLOAT_SUFFIX.match(v))
    datey = sum(1 for v in vals if ISO.match(v) or MDYYYY.match(v))
    numeric = ints + sci + fsuf + dec
    if datey + ints >= 0.9 * n and datey >= 0.5 * n:
        return "date"
    if (ints + sci + fsuf) >= 0.9 * n and dec == 0:
        lengths = [len(v) for v in vals if INT.match(v)] or [0]
        if sci or statistics.median(lengths) >= 7 or ID_HINT.search(header):
            return "identifier"
        return "integer"
    if numeric >= 0.9 * n:
        return "measure"
    return "text"


def _decimals(v: str) -> int:
    return len(v.split(".")[1]) if "." in v else 0


class Scanner:
    def __init__(self, profile: str = "generic", widths: dict[str, int] | None = None,
                 dayfirst: bool = False):
        self.profile = profile
        self.widths = widths or {}
        self.dayfirst = dayfirst

    # -- public ---------------------------------------------------------
    def scan(self, table: Table, path: str = "") -> Report:
        findings: list[Finding] = []
        columns: list[ColumnProfile] = []
        signature: Counter = Counter()
        collisions: dict[str, dict] = {}
        for j, name in enumerate(table.header):
            col = [v.strip() for v in table.column(j)]
            vals = [v for v in col if v]
            kind = _classify(name, vals)
            prof = ColumnProfile(name, kind, len(vals))
            found = self._mojibake(name, col)
            if kind in ("identifier", "integer"):
                found += self._identifier(name, col, kind)
            elif kind == "date":
                found += self._serial_dates(name, col)
            elif kind == "measure":
                found += self._measure(name, col)
            elif kind == "text":
                found += self._coerced_dates(name, col)
            for f in found:
                prof.findings[f.kind] += 1
            columns.append(prof)
            findings.extend(found)
            coll = self._collisions(col, found)
            if coll:
                collisions[name] = coll
            signature.update(self._signature(col, kind))
        findings.sort(key=lambda f: (f.row, table.header.index(f.column)))
        return Report(path, len(table.rows), table.encoding, columns, findings,
                      collisions, signature, list(table.notes))

    # -- checks -----------------------------------------------------------
    def _mojibake(self, name: str, col: list[str]) -> list[Finding]:
        out = []
        for i, v in enumerate(col, 1):
            fixed = fix_mojibake(v)
            if fixed is None:
                continue
            if "\ufffd" in fixed or ("?" in fixed and "?" not in v):
                out.append(Finding(i, name, "mojibake", LOST, v, fixed,
                                   "UTF-8 read as Windows-1252; some bytes were not recoverable"))
            else:
                out.append(Finding(i, name, "mojibake", FIXABLE, v, fixed,
                                   "UTF-8 text decoded as Windows-1252 and saved again"))
        return out

    def _identifier(self, name: str, col: list[str], kind: str) -> list[Finding]:
        out: list[Finding] = []
        base = []                                   # value with any .0 removed
        for i, v in enumerate(col, 1):
            m = FLOAT_SUFFIX.match(v)
            if m:
                base.append(m.group(1))
                out.append(Finding(i, name, "float_suffix", FIXABLE, v, m.group(1),
                                   "integer identifier written as a float"))
            else:
                base.append(v)

        # Scientific notation: digits beyond the mantissa are gone for good.
        for i, v in enumerate(col, 1):
            sd = sci_digits(v)
            if not sd:
                continue
            digits, total = sd
            if total < 12 and kind != "identifier":
                continue
            out.append(Finding(i, name, "scientific_notation", LOST, v, None,
                               f"{total}-digit value; only the first {len(digits)} digits "
                               f"survive ({digits}…)"))

        # Digits past the 15th turned into zeros.
        longs = [(i, v) for i, v in enumerate(base, 1) if INT.match(v) and len(v) >= 16]
        if longs:
            zeroed = [(i, v) for i, v in longs if set(v[15:]) == {"0"}]
            expected = sum(10.0 ** -(len(v) - 15) for _, v in longs)
            if zeroed and len(zeroed) > 3 * expected + 1:
                for i, v in zeroed:
                    out.append(Finding(i, name, "digits_zeroed", LOST, v, None,
                                       f"digits after the 15th are zero in {len(zeroed)} of "
                                       f"{len(longs)} long values (chance: ~{expected:.2f})"))

        out += self._leading_zeros(name, base)
        return out

    def _leading_zeros(self, name: str, base: list[str]) -> list[Finding]:
        out: list[Finding] = []
        ints = [(i, v) for i, v in enumerate(base, 1) if INT.match(v)]
        if not ints:
            return out
        phoneish = bool(PHONE_HINT.search(name))
        if self.profile == "pk":
            share = sum(1 for _, v in ints if PK_MOBILE_STRIPPED.match(v)) / len(ints)
            if phoneish or share >= 0.9:
                for i, v in ints:
                    if PK_MOBILE_STRIPPED.match(v):
                        out.append(Finding(i, name, "leading_zero", FIXABLE, v, "0" + v,
                                           "Pakistani mobile number lost its leading 0"))
            intl = sum(1 for _, v in ints if PK_INTL_STRIPPED.match(v)) / len(ints)
            plus_seen = any(v.startswith("+92") for v in base)
            if phoneish or intl >= 0.9:
                for i, v in ints:
                    if PK_INTL_STRIPPED.match(v):
                        if plus_seen:
                            out.append(Finding(i, name, "plus_lost", INFERRED, v, "+" + v,
                                               "other rows keep the + prefix"))
                        else:
                            out.append(Finding(i, name, "plus_lost", INFO, v, None,
                                               "+92 number stored without its +; "
                                               "the original may or may not have had it"))
            if out:
                return out
        width = self.widths.get(name)
        if width is None:
            zero_led = Counter(len(v) for _, v in ints if v.startswith("0") and len(v) > 1)
            if zero_led:
                width, count = zero_led.most_common(1)[0]
                if count < 0.8 * sum(zero_led.values()):
                    width = None
        if width:
            for i, v in ints:
                if width - 3 <= len(v) < width:
                    out.append(Finding(i, name, "leading_zero", FIXABLE, v, v.zfill(width),
                                       f"other values are {width} digits with leading zeros"))
            return out
        if ID_HINT.search(name):
            lengths = Counter(len(v) for _, v in ints)
            top, top_n = lengths.most_common(1)[0]
            short = [(i, v) for i, v in ints if top - 3 <= len(v) < top]
            if top_n >= 0.6 * len(ints) and short and len(short) <= 0.4 * len(ints):
                for i, v in short:
                    out.append(Finding(i, name, "leading_zero", SUSPECT, v, None,
                                       f"most values are {top} digits; pass --width "
                                       f"{name}={top} if this code is zero-padded"))
        return out

    def _serial_dates(self, name: str, col: list[str]) -> list[Finding]:
        out = []
        for i, v in enumerate(col, 1):
            if INT.match(v) and 20000 <= int(v) <= 80000:
                d = EXCEL_EPOCH + timedelta(days=int(v))
                out.append(Finding(i, name, "serial_date", FIXABLE, v, d.isoformat(),
                                   "spreadsheet date serial number (1900 system)"))
        return out

    def _measure(self, name: str, col: list[str]) -> list[Finding]:
        vals = [(i, v) for i, v in enumerate(col, 1) if v and not sci_digits(v)]
        if not vals:
            return []
        places = Counter(_decimals(v) for _, v in vals)
        top = max(places)
        if top == 0 or top > 4 or places[top] < 0.05 * len(vals) or len(places) < 2:
            return []
        out = []
        for i, v in vals:
            d = _decimals(v)
            if d < top:
                fixed = f"{Decimal(v):.{top}f}"
                out.append(Finding(i, name, "trailing_zeros", INFO, v, fixed,
                                   f"other values carry {top} decimals"))
        return out

    def _coerced_dates(self, name: str, col: list[str]) -> list[Finding]:
        dmon = [(i, v) for i, v in enumerate(col, 1) if DMON.match(v)]
        lo = [(i, v) for i, v in enumerate(col, 1) if MMDDYY.match(v)]
        nonempty = [v for v in col if v]
        dated = len(dmon) + len(lo)
        if not dated or not nonempty:
            return []
        others = [v for v in nonempty if not DMON.match(v) and not MMDDYY.match(v)]
        if len(others) < 0.1 * len(nonempty):
            return []                                  # it is a date column
        pairs = [PAIR.match(v) for v in others]
        seps = Counter(m.group(2) for m in pairs if m)
        padded = sum(1 for m in pairs if m and (m.group(1).startswith("0") or
                                                m.group(3).startswith("0")))
        evidence = bool(seps)
        out = []
        years = Counter(v[-2:] for _, v in lo)
        for i, v in dmon:
            m = DMON.match(v)
            month, day = MONTHS.index(m.group(2)) + 1, int(m.group(1))
            sep = seps.most_common(1)[0][0] if seps else "-"
            out.append(self._coerced(i, name, v, month, day, sep, padded > 0, evidence))
        for i, v in lo:
            m = MMDDYY.match(v)
            if len(years) > 1 and years[v[-2:]] < 0.5 * len(lo):
                continue
            month, day = int(m.group(1)), int(m.group(2))
            if self.dayfirst:
                month, day = day, month
            sep = seps.most_common(1)[0][0] if seps else "/"
            out.append(self._coerced(i, name, v, month, day, sep, padded > 0, evidence))
        return out

    @staticmethod
    def _coerced(i: int, name: str, v: str, month: int, day: int, sep: str,
                 padded: bool, evidence: bool) -> Finding:
        fmt = (lambda x: f"{x:02d}") if padded else str
        guess = f"{fmt(month)}{sep}{fmt(day)}"
        sev = INFERRED if evidence else SUSPECT
        note = ("text code converted to a date; neighbours look like "
                f"'N{sep}N'" if evidence else "date inside a text column; original form unknown")
        return Finding(i, name, "code_became_date", sev, v, guess if evidence else None, note)

    # -- summaries --------------------------------------------------------
    @staticmethod
    def _collisions(col: list[str], found: list[Finding]) -> dict | None:
        lost_rows = {f.row for f in found if f.kind in ("scientific_notation", "digits_zeroed")}
        if not lost_rows:
            return None
        groups = defaultdict(list)
        for i in lost_rows:
            groups[col[i - 1]].append(i)
        shared = {k: v for k, v in groups.items() if len(v) > 1}
        if not shared:
            return None
        rows = sum(len(v) for v in shared.values())
        return {"rows_sharing_a_value": rows, "distinct_values": len(shared),
                "largest_group": max(len(v) for v in shared.values())}

    @staticmethod
    def _signature(col: list[str], kind: str) -> Counter:
        sig: Counter = Counter()
        for v in col:
            m = SCI.match(v)
            if m:
                if len(m.group(5)) == 3:
                    sig["E+0NN exponent (LibreOffice)"] += 1
                elif "e" in v:
                    sig["lowercase e exponent (Python/pandas float)"] += 1
                else:
                    sig["E+NN exponent (Excel General format)"] += 1
            elif FLOAT_SUFFIX.match(v) and kind != "measure":
                sig[".0 suffix (float column, e.g. pandas with blanks)"] += 1
            elif DMON.match(v):
                sig["d-Mon date (Excel)"] += 1
            elif MMDDYY.match(v):
                sig["MM/DD/YY date (LibreOffice)"] += 1
            elif fix_mojibake(v):
                sig["UTF-8 read as Windows-1252"] += 1
        return sig


def scan(table: Table, path: str = "", **kwargs) -> Report:
    return Scanner(**kwargs).scan(table, path)


def parse_widths(items: list[str] | None) -> dict[str, int]:
    out = {}
    for item in items or []:
        col, _, w = item.rpartition("=")
        try:
            out[col] = int(w)
        except ValueError as exc:
            raise ValueError(f"--width expects COLUMN=N, got {item!r}") from exc
    return out


__all__ = ["Finding", "Report", "Scanner", "scan", "parse_widths", "SEVERITY_ORDER"]
