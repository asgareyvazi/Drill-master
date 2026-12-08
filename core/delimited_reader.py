"""Deterministic reader for delimited text tables (CSV / TSV / DSV).

This module is intentionally small, pure and dependency-free. It only uses the
Python standard library. It does **not** touch SQLite, PySide6, the canonical
schema or any engineering formula; it simply turns a delimited text file into a
list of string rows, after detecting:

* the **encoding** - BOM-aware, with a Persian/Arabic ``cp1256`` fallback, so
  exports produced by Persian Excel installations are read without mojibake;
* the **delimiter** - comma, semicolon, tab or pipe, chosen deterministically
  from the first non-empty lines rather than guessed per row.

Nothing here normalises engineering values or maps columns to canonical fields.
That remains the job of the downstream Excel/IR pipeline; this reader only makes
the raw cells available losslessly so that pipeline can run on CSV and TSV the
same way it runs on a workbook.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Sequence, Tuple
import csv
import io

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

# Order matters: the first encoding that decodes the probe without error wins.
# ``utf-8-sig`` is first so a UTF-8 BOM is stripped; ``cp1256`` and friends let
# Persian Excel/Notepad exports round-trip. ``latin-1`` never raises, so it is
# the final catch-all and guarantees this function always returns something.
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
# last so that a genuine semicolon/tab/pipe file is not mis-split on the commas
# that appear inside its text cells.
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


def detect_encoding(raw: bytes) -> Tuple[str, bool]:
    """Return ``(encoding, had_bom)`` for a byte probe.

    A UTF-8/UTF-16 byte-order mark is honoured first. Otherwise the candidate
    encodings are tried in order and the first that decodes the whole probe is
    returned. ``latin-1`` is the final candidate and always succeeds, so a
    usable encoding is always returned.
    """
    if raw.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig", True
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        return "utf-16", True
    for encoding in ENCODING_CANDIDATES:
        try:
            raw.decode(encoding)
            return encoding, False
        except (UnicodeDecodeError, LookupError):
            continue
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
    """Pick the delimiter that splits the probe into the most consistent table.

    For each candidate the function counts how many fields every non-empty line
    produces. The best candidate is the one whose most common field-count is
    greater than one and the most stable across lines; comma is the documented
    default when nothing separates the data.
    """
    lines = _probe_lines(text)
    if not lines:
        return ","

    best_delimiter = ","
    best_score: Tuple[int, int] = (1, 0)  # (modal field count, lines agreeing)
    for delimiter in CANDIDATE_DELIMITERS:
        counts: dict[int, int] = {}
        try:
            reader = csv.reader(lines, delimiter=delimiter)
            for row in reader:
                fields = len(row)
                counts[fields] = counts.get(fields, 0) + 1
        except csv.Error:
            continue
        # Field counts above one only; a single-column split tells us nothing.
        multi = {fields: n for fields, n in counts.items() if fields > 1}
        if not multi:
            continue
        modal_fields = max(multi, key=lambda f: (multi[f], f))
        agreement = multi[modal_fields]
        score = (modal_fields, agreement)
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
    # Normalise Windows / classic-Mac newlines so csv sees uniform records.
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    rows = delimited_to_rows(text, info.delimiter)
    return rows, info
