"""Format-aware routing for the standard DrillMaster import pipeline.

This module only decides which engine should receive a file.  It does not
parse documents or write to SQLite.  Known structured workbooks stay on the
existing deterministic Excel path; document-style inputs can use the external
MinerU adapter.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Optional

from core.mineru_engine import IMAGE_SUFFIXES, SUPPORTED_SUFFIXES


IMPORT_FILE_SUFFIXES = (
    ".xlsx", ".xlsm", ".csv", ".pdf", ".docx", ".pptx", *sorted(IMAGE_SUFFIXES)
)
IMPORT_FILE_FILTER = (
    f"Supported reports ({' '.join(f'*{suffix}' for suffix in IMPORT_FILE_SUFFIXES)});;All files (*)"
)


@dataclass(frozen=True)
class ImportRoute:
    source_file: str
    engine: str
    reason: str
    fallback_engine: Optional[str] = None


@dataclass(frozen=True)
class ImportFileIssue:
    """A file the import picker/drop handler must not enqueue."""

    path: str
    reason: str


def validate_import_files(paths: Iterable[str | Path]) -> tuple[list[str], list[ImportFileIssue]]:
    """Separate usable local report files from clear, actionable selection errors.

    This is intentionally a metadata-only check. It never opens or reads a file;
    the existing queue fingerprints it and the importer performs the real format
    and content validation before showing a preview or saving anything.
    """
    accepted: list[str] = []
    issues: list[ImportFileIssue] = []
    for raw_path in paths:
        source = str(raw_path) if raw_path is not None else ""
        if not source.strip():
            issues.append(ImportFileIssue(source, "No file path was provided."))
            continue
        try:
            path = Path(source).expanduser()
            if not path.exists():
                issues.append(ImportFileIssue(source, "File not found; it may have been moved."))
                continue
            if not path.is_file():
                issues.append(ImportFileIssue(source, "Choose a file, not a folder."))
                continue
            route = route_file(str(path))
        except (OSError, RuntimeError, ValueError) as exc:
            issues.append(ImportFileIssue(source, f"The file path could not be checked ({type(exc).__name__})."))
            continue
        if route.engine == "unsupported":
            if path.suffix.lower() == ".xls":
                reason = "Older .xls workbooks are not supported; open and save this file as .xlsx."
            else:
                reason = route.reason
            issues.append(ImportFileIssue(source, reason))
            continue
        accepted.append(str(path))
    return accepted, issues


def route_file(
    source_file: str,
    *,
    template_matcher: Optional[Callable[[list[str]], object]] = None,
) -> ImportRoute:
    """Return a route without invoking any external process.

    ``template_matcher`` is the existing Excel template matcher supplied by
    the UI layer.  If it is unavailable, an XLSX is conservatively considered
    unknown and may use MinerU rather than being silently treated as a known
    structured workbook.
    """
    path = Path(source_file)
    suffix = path.suffix.lower()
    if suffix in {".xlsx", ".xlsm"}:
        # Excel is always handled by the deterministic Excel/IR extractor.
        # Templates are optional configuration that improves coverage; they
        # are not an identity gate and XLSX never depends on MinerU.
        return ImportRoute(
            str(path),
            "excel_intelligence",
            "generic Excel IR extraction" if template_matcher is None else "Excel IR extraction with optional template",
        )
    if suffix == ".csv":
        return ImportRoute(str(path), "csv", "CSV remains on the existing deterministic converter")
    if suffix == ".pdf":
        return ImportRoute(str(path), "mineru", "PDF document intelligence", fallback_engine="pdf_fallback")
    if suffix in {".docx", ".pptx"} or suffix in IMAGE_SUFFIXES:
        return ImportRoute(str(path), "mineru", f"MinerU primary parser for {suffix[1:].upper()}")
    if suffix == ".xls":
        return ImportRoute(str(path), "unsupported", "legacy XLS requires conversion to XLSX")
    if suffix not in SUPPORTED_SUFFIXES:
        return ImportRoute(str(path), "unsupported", f"unsupported import format: {suffix or '<none>'}")
    return ImportRoute(str(path), "unsupported", f"unsupported import format: {suffix}")


def _sheet_names(path: Path) -> list[str]:
    try:
        from core.workbook_io import load_workbook_readonly_safe as load_workbook

        workbook = load_workbook(path, read_only=True, data_only=True)
        try:
            return [sheet.title for sheet in workbook.worksheets]
        finally:
            workbook.close()
    except Exception:
        return []
