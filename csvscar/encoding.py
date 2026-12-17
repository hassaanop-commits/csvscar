"""Reading CSV bytes and undoing UTF-8 text that was decoded as Windows-1252."""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field

# Windows-1252 leaves five bytes undefined. Different decoders map them
# differently: Python refuses, Windows maps 0x81 -> U+0081, LibreOffice maps
# 0x81 -> U+F181 (private use). We accept these spellings on the way back.
_DECODE = []
for _b in range(256):
    try:
        _DECODE.append(bytes([_b]).decode("cp1252"))
    except UnicodeDecodeError:
        _DECODE.append(chr(_b))
_ENCODE = {ch: b for b, ch in enumerate(_DECODE)}
for _b in (0x81, 0x8D, 0x8F, 0x90, 0x9D):
    _ENCODE[chr(0xF000 + _b)] = _b
    _ENCODE[chr(0xF100 + _b)] = _b
for _b in range(0x80, 0xA0):          # C1 controls from latin-1 style decoders
    _ENCODE.setdefault(chr(_b), _b)

# Characters that start a UTF-8 multi-byte sequence once misread as cp1252.
_LEADS = set(_DECODE[b] for b in range(0xC2, 0xF5))


def decode_cp1252(data: bytes) -> str:
    """Decode bytes as Windows-1252 the way Windows does (never raises)."""
    return "".join(_DECODE[b] for b in data)


def encode_cp1252(text: str) -> bytes:
    """Inverse of :func:`decode_cp1252`; characters outside cp1252 become '?'."""
    return bytes(_ENCODE.get(ch, 0x3F) for ch in text)


def fix_mojibake(text: str, max_rounds: int = 3) -> str | None:
    """Return the repaired string if ``text`` is UTF-8 that was read as cp1252.

    Only reversible cases are repaired: every character must map back to a
    byte and the bytes must be valid UTF-8. Genuine Latin text such as
    ``"café"`` does not satisfy that and is left alone.
    """
    if text.isascii() or not any(ch in _LEADS for ch in text):
        return None
    current = text
    for _ in range(max_rounds):
        if current.isascii() or not any(ch in _LEADS for ch in current):
            break
        try:
            raw = bytes(_ENCODE[ch] for ch in current)
        except KeyError:
            break
        try:
            decoded = raw.decode("utf-8")
        except UnicodeDecodeError:
            break
        if decoded == current:
            break
        current = decoded
    return current if current != text else None


@dataclass
class Table:
    header: list[str]
    rows: list[list[str]]
    encoding: str = "utf-8"
    notes: list[str] = field(default_factory=list)

    def column(self, j: int) -> list[str]:
        return [r[j] if j < len(r) else "" for r in self.rows]


def parse_text(text: str, encoding: str = "utf-8") -> Table:
    try:
        dialect = csv.Sniffer().sniff(text[:20000], delimiters=",;\t|")
        delim = dialect.delimiter
    except csv.Error:
        delim = ","
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delim)
    rows = [r for r in reader if r]
    if not rows:
        return Table([], [], encoding)
    width = len(rows[0])
    body = [r + [""] * (width - len(r)) if len(r) < width else r for r in rows[1:]]
    return Table(rows[0], body, encoding)


def read_table(path: str) -> Table:
    data = open(path, "rb").read()
    notes = []
    if data.startswith(b"\xef\xbb\xbf"):
        text, enc = data[3:].decode("utf-8", errors="replace"), "utf-8-sig"
    else:
        try:
            text, enc = data.decode("utf-8"), "utf-8"
        except UnicodeDecodeError:
            text, enc = decode_cp1252(data), "cp1252"
            notes.append("file is not valid UTF-8; decoded as Windows-1252")
    table = parse_text(text, enc)
    table.notes.extend(notes)
    return table


def write_table(path: str, header: list[str], rows: list[list[str]],
                encoding: str = "utf-8") -> None:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    data = buf.getvalue()
    raw = encode_cp1252(data) if encoding == "cp1252" else data.encode(encoding)
    with open(path, "wb") as fh:
        fh.write(raw)
