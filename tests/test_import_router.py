"""Routing tests for deterministic Excel and external document paths."""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook

from core.import_router import route_file


def _workbook(path: Path, sheets: list[str]) -> None:
    workbook = Workbook()
    workbook.active.title = sheets[0]
    for name in sheets[1:]:
        workbook.create_sheet(name)
    workbook.save(path)
    workbook.close()


def test_pdf_docx_pptx_and_images_route_to_mineru(tmp_path):
    for suffix in (".pdf", ".docx", ".pptx", ".png"):
        path = tmp_path / f"input{suffix}"
        path.write_bytes(b"fixture")
        route = route_file(str(path))
        assert route.engine == "mineru"
        if suffix == ".pdf":
            assert route.fallback_engine == "pdf_fallback"


def test_known_structured_excel_stays_on_excel_intelligence(tmp_path):
    path = tmp_path / "known.xlsx"
    _workbook(path, ["DDR Remark", "DDR Data"])

    route = route_file(str(path), template_matcher=lambda sheets: {"name": "known"})
    assert route.engine == "excel_intelligence"
    assert route.fallback_engine is None


def test_unknown_excel_stays_on_template_independent_excel_ir(tmp_path):
    path = tmp_path / "unknown.xlsx"
    _workbook(path, ["Document", "Tables"])

    route = route_file(str(path), template_matcher=lambda sheets: None)
    assert route.engine == "excel_intelligence"
    assert route.fallback_engine is None


def test_csv_and_legacy_xls_preserve_existing_rules(tmp_path):
    csv_path = tmp_path / "input.csv"
    csv_path.write_text("a,b\n1,2\n", encoding="utf-8")
    assert route_file(str(csv_path)).engine == "csv"

    xls_path = tmp_path / "input.xls"
    xls_path.write_bytes(b"legacy")
    assert route_file(str(xls_path)).engine == "unsupported"


def test_selection_validation_accepts_supported_files_and_explains_skipped_ones(tmp_path):
    from core.import_router import validate_import_files

    workbook = tmp_path / "daily.xlsx"
    workbook.write_bytes(b"synthetic workbook")
    pdf = tmp_path / "scan.pdf"
    pdf.write_bytes(b"synthetic pdf")
    legacy = tmp_path / "old.xls"
    legacy.write_bytes(b"legacy workbook")
    unsupported = tmp_path / "notes.txt"
    unsupported.write_text("not an import type", encoding="utf-8")
    folder = tmp_path / "folder.pdf"
    folder.mkdir()
    missing = tmp_path / "gone.csv"

    accepted, issues = validate_import_files([workbook, pdf, legacy, unsupported, folder, missing])

    assert [Path(path).name for path in accepted] == ["daily.xlsx", "scan.pdf"]
    reasons = {Path(issue.path).name: issue.reason for issue in issues}
    assert "save this file as .xlsx" in reasons["old.xls"]
    assert "unsupported import format" in reasons["notes.txt"]
    assert reasons["folder.pdf"] == "Choose a file, not a folder."
    assert reasons["gone.csv"] == "File not found; it may have been moved."


def test_picker_filter_matches_importable_routes_and_offers_all_files():
    from core.import_router import IMPORT_FILE_FILTER, IMPORT_FILE_SUFFIXES

    for suffix in IMPORT_FILE_SUFFIXES:
        assert f"*{suffix}" in IMPORT_FILE_FILTER
        assert route_file(f"report{suffix}").engine != "unsupported"
    assert "*.gif" in IMPORT_FILE_FILTER and "*.bmp" in IMPORT_FILE_FILTER
    assert "All files (*)" in IMPORT_FILE_FILTER
    assert "*.xls " not in IMPORT_FILE_FILTER
