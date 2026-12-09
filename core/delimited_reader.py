"""Deterministic reader for delimited text tables (CSV / TSV / DSV).

This module is intentionally small, pure and dependency-free. It only uses the
Python standard library. It does **not** touch SQLite, PySide6, the canonical
schema or any engineering formula; it simply turns a delimited text file into a
list of string rows, after detecting:

* the **encoding** - BOM-aware, with deterministic UTF-8, Persian/Arabic
  ``cp1256`` and Western ``cp1252`` handling;
* the **delimiter** - comma, semicolon, tab or pipe, chosen deterministically
  from the first non-empty lines rather than guessed per row.

Nothing here normalises engineering values or maps columns to canonical fields.
That remains the job of the downstream Excel/IR pipeline; this reader only makes
the raw cells available losslessly so that pipeline can run on CSV and TSV the
same way it runs on a workbook.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from pathlib import Path
from typing import List, Tuple

__all__ = [
    "DialectInfo",
    "CANDIDATE_DELIMITERS",
    "ENCODING_CANDIDATES",
    "detect_encoding",
    "detect_delimiter",
    "sniff",
    "read_delimited",
    "delimited_to_rows",
]

# These are the supported non-Unicode fallbacks. Detection does not simply use
# the first single-byte codec that decodes: cp1256 and cp1252 overlap heavily,
# and doing that corrupts Western names such as "José" into Arabic characters.
ENCODING_CANDIDATES: Tuple[str, ...] = (
    "utf-8-sig",
    "utf-8",
    "cp1256",
    "windows-1256",
    "iso-8859-6",
    "cp1252",
    "latin-1",
)

# Candidate single-character field separators, most-specific first. Comma is
# last so a semicolon/tab/pipe file is not mis-split on decimal or narrative
# commas inside its cells.
CANDIDATE_DELIMITERS: Tuple[str, ...] = (";", "\t", "|", ",")

_PROBE_BYTES = 65536
_MAX_PROBE_LINES = 40


@dataclass(frozen=True)
class DialectInfo:
    """What was detected about a delimited file before it is read."""

    encoding: str
    delimiter: str
    had_bom: bool

    @property
    def delimiter_name(self) -> str:
        return {
            ",": "comma",
            ";": "semicolon",
            "\t": "tab",
            "|": "pipe",
        }.get(self.delimiter, "comma")


def _is_arabic_character(character: str) -> bool:
    codepoint = ord(character)
    return (
        0x0600 <= codepoint <= 0x06FF
        or 0x0750 <= codepoint <= 0x077F
        or 0x08A0 <= codepoint <= 0x08FF
        or 0xFB50 <= codepoint <= 0xFDFF
        or 0xFE70 <= codepoint <= 0xFEFF
    )


def _looks_arabic(text: str) -> bool:
    """Return True only when Arabic-script text is substantial, not incidental.

    Many Western cp1252 bytes also decode under cp1256. Requiring both at least
    two Arabic characters and a strong share of the letters prevents a Western
    CSV containing accents from being silently decoded as cp1256, while normal
    Persian/Arabic report headings still select cp1256 deterministically.
    """

    letters = [character for character in text if character.isalpha()]
    if not letters:
        return False
    arabic_count = sum(_is_arabic_character(character) for character in letters)
    return arabic_count >= 2 and arabic_count / len(letters) >= 0.40


def detect_encoding(raw: bytes) -> Tuple[str, bool]:
    """Return ``(encoding, had_bom)`` for a byte probe.

    Unicode byte-order marks are authoritative. BOM-less UTF-8 is preferred.
    For legacy single-byte files, cp1256 is selected only when its decoded text
    is substantially Arabic-script; otherwise cp1252 is preferred for Western
    Excel exports. Latin-1 is the final total fallback.
    """

    if raw.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig", True
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        return "utf-16", True

    try:
        raw.decode("utf-8")
        return "utf-8", False
    except UnicodeDecodeError:
        pass

    try:
        cp1256_text = raw.decode("cp1256")
    except UnicodeDecodeError:
        cp1256_text = ""
    if cp1256_text and _looks_arabic(cp1256_text):
        return "cp1256", False

    try:
        raw.decode("cp1252")
        return "cp1252", False
    except UnicodeDecodeError:
        pass

    try:
        iso_arabic = raw.decode("iso-8859-6")
    except UnicodeDecodeError:
        iso_arabic = ""
    if iso_arabic and _looks_arabic(iso_arabic):
        return "iso-8859-6", False

    # latin-1 maps every byte and guarantees a usable, lossless fallback.
    return "latin-1", False


def _probe_lines(text: str) -> List[str]:
    lines: List[str] = []
    for line in text.splitlines():
        if line.strip():
            lines.append(line)
        if len(lines) >= _MAX_PROBE_LINES:
            break
    return lines


def detect_delimiter(text: str) -> str:
    """Pick the delimiter that produces the most consistently shaped table.

    Stability across probe lines is more important than the largest accidental
    field count. This prevents commas inside one narrative cell from defeating
    the real semicolon/tab/pipe delimiter. Comma remains the documented default
    when no candidate creates a multi-column table.
    """

    lines = _probe_lines(text)
    if not lines:
        return ","

    best_delimiter = ","
    best_score: Tuple[float, int, int] = (0.0, 0, 0)
    for delimiter in CANDIDATE_DELIMITERS:
        counts: dict[int, int] = {}
        try:
            reader = csv.reader(lines, delimiter=delimiter)
            for row in reader:
                fields = len(row)
                counts[fields] = counts.get(fields, 0) + 1
        except csv.Error:
            continue
        multi = {fields: count for fields, count in counts.items() if fields > 1}
        if not multi:
            continue
        modal_fields = max(multi, key=lambda field_count: (multi[field_count], field_count))
        agreement = multi[modal_fields]
        score = (agreement / len(lines), agreement, modal_fields)
        if score > best_score:
            best_score = score
            best_delimiter = delimiter
    return best_delimiter


def sniff(path: str | Path) -> DialectInfo:
    """Detect encoding and delimiter for a delimited file without reading it all."""

    probe = Path(path).read_bytes()[:_PROBE_BYTES]
    encoding, had_bom = detect_encoding(probe)
    text = probe.decode(encoding, errors="replace")
    delimiter = detect_delimiter(text)
    return DialectInfo(encoding=encoding, delimiter=delimiter, had_bom=had_bom)


def delimited_to_rows(text: str, delimiter: str) -> List[List[str]]:
    """Parse already-decoded text into rows of string cells."""

    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    return [[cell for cell in row] for row in reader]


def read_delimited(path: str | Path) -> Tuple[List[List[str]], DialectInfo]:
    """Read a CSV/TSV/DSV file losslessly into ``(rows, dialect)``.

    Encoding and delimiter are detected from a probe, then the whole file is
    decoded with that encoding and split with that delimiter. Cells are returned
    exactly as written; no value is normalised, typed or dropped here.
    """

    info = sniff(path)
    raw = Path(path).read_bytes()
    text = raw.decode(info.encoding, errors="replace")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    rows = delimited_to_rows(text, info.delimiter)
    return rows, info
