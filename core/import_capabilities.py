"""Single source of truth for which file formats DrillMaster can import.

This module is pure data plus lookups. It does not parse files, does not call
any external engine, does not touch SQLite and contains no engineering
formulas. The import dialog and the documentation read the matrix from here so
that a user is told the truth about a format *before* choosing a file.

Statuses
--------
``supported``       deterministic built-in path, no extra software needed
``optional_engine`` works only when an optional engine is installed/configured
                    (for example the PDF/Word/image document parser)
``convert_first``   not read directly; the user must convert it first
``not_implemented`` recognised format, parser is only a placeholder today
``unsupported``     not an import format

The matrix must agree with ``core.import_router.route_file``; the parity is
enforced by ``tests/test_import_capabilities.py``.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Tuple

SUPPORTED = "supported"
OPTIONAL_ENGINE = "optional_engine"
CONVERT_FIRST = "convert_first"
NOT_IMPLEMENTED = "not_implemented"
UNSUPPORTED = "unsupported"

ROUTABLE_STATUSES = frozenset({SUPPORTED, OPTIONAL_ENGINE})


@dataclass(frozen=True)
class ImportCapability:
    suffix: str
    label: str
    status: str
    engine: str
    note: str

    @property
    def routable(self) -> bool:
        """True when the router sends this suffix to a real engine."""
        return self.status in ROUTABLE_STATUSES


_IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff")

_DELIMITED_NOTE = (
    "Deterministic delimited-text reader; encoding (UTF-8 with/without BOM, "
    "UTF-16, Persian/Arabic cp1256) and delimiter (comma, semicolon, tab, pipe) "
    "are detected from the file content, not from the suffix."
)

_MATRIX: Tuple[ImportCapability, ...] = (
    ImportCapability(
        ".xlsx", "Excel workbook", SUPPORTED, "excel_intelligence",
        "Deterministic workbook reader; no external engine needed.",
    ),
    ImportCapability(
        ".xlsm", "Excel macro-enabled workbook", SUPPORTED, "excel_intelligence",
        "Read like .xlsx; macros are never executed.",
    ),
    ImportCapability(".csv", "CSV table", SUPPORTED, "csv", _DELIMITED_NOTE),
    ImportCapability(".tsv", "Tab-separated table", SUPPORTED, "csv", _DELIMITED_NOTE),
    ImportCapability(".tab", "Tab-separated table", SUPPORTED, "csv", _DELIMITED_NOTE),
    ImportCapability(
        ".pdf", "PDF report", OPTIONAL_ENGINE, "mineru",
        "Document parser when installed; otherwise the built-in PDF table fallback is offered.",
    ),
    ImportCapability(
        ".docx", "Word document", OPTIONAL_ENGINE, "mineru",
        "Requires the optional document parser.",
    ),
    ImportCapability(
        ".pptx", "PowerPoint presentation", OPTIONAL_ENGINE, "mineru",
        "Requires the optional document parser.",
    ),
    *(
        ImportCapability(
            suffix, "Scanned image", OPTIONAL_ENGINE, "mineru",
            "Requires the optional document parser; OCR availability is reported explicitly.",
        )
        for suffix in _IMAGE_SUFFIXES
    ),
    ImportCapability(
        ".xls", "Legacy Excel workbook", CONVERT_FIRST, "unsupported",
        "Save as .xlsx in Excel, then import the converted file.",
    ),
    ImportCapability(
        ".txt", "Plain text", UNSUPPORTED, "unsupported",
        "Free-form text is not treated as a table. Rename a genuine delimited export to .csv or .tsv.",
    ),
    ImportCapability(
        ".las", "LAS well log", NOT_IMPLEMENTED, "unsupported",
        "Recognised format; the parser is a placeholder and imports nothing yet.",
    ),
    ImportCapability(
        ".witsml", "WITSML document", NOT_IMPLEMENTED, "unsupported",
        "Recognised format; the parser is a placeholder and imports nothing yet.",
    ),
    ImportCapability(
        ".xml", "XML (possible WITSML)", NOT_IMPLEMENTED, "unsupported",
        "Only structural validation exists today; no data is imported.",
    ),
)


def capability_matrix() -> Tuple[ImportCapability, ...]:
    """All known formats, in display order."""
    return _MATRIX


def capability_for(source_file: str) -> ImportCapability:
    """Capability for a path; unknown suffixes are reported as unsupported."""
    suffix = Path(str(source_file)).suffix.lower()
    for item in _MATRIX:
        if item.suffix == suffix:
            return item
    shown = suffix or "<none>"
    return ImportCapability(
        suffix, "Unknown format", UNSUPPORTED, "unsupported",
        f"Unsupported import format: {shown}",
    )


def routable_suffixes() -> frozenset:
    """Suffixes the router actually sends to an engine."""
    return frozenset(item.suffix for item in _MATRIX if item.routable)


def file_dialog_filter() -> str:
    """Qt-style name filter string built from the matrix, for the import dialog.

    Only routable formats are offered as named groups so the dialog never
    advertises a format the router will reject. An ``All files`` entry is kept
    so a user can still pick a file and receive the matrix's explanation.
    """
    excel = " ".join(f"*{i.suffix}" for i in _MATRIX if i.engine == "excel_intelligence" and i.routable)
    delimited = " ".join(f"*{i.suffix}" for i in _MATRIX if i.engine == "csv" and i.routable)
    documents = " ".join(f"*{i.suffix}" for i in _MATRIX if i.engine == "mineru" and i.routable)
    everything = " ".join(filter(None, (excel, delimited, documents)))
    return ";;".join(
        (
            f"All importable files ({everything})",
            f"Excel workbooks ({excel})",
            f"Delimited text tables ({delimited})",
            f"Documents and scans ({documents})",
            "All files (*)",
        )
    )
