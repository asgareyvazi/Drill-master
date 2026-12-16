"""Qt-free tests for the read-only DDR import preparation pipeline."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from core.ddr_import_pipeline import has_meaningful_canonical_data, prepare_import
from core.import_router import route_file


def test_csv_is_converted_then_sent_through_the_excel_extractor(tmp_path):
    source = tmp_path / "daily-report.csv"
    source.write_text("Well Name,Report Date,Depth\nSYN-01,2026-01-02,1234.5\n", encoding="utf-8")
    calls = []

    def extract_file(workbook_path, **kwargs):
        workbook_path = Path(workbook_path)
        calls.append((workbook_path, dict(kwargs)))
        assert workbook_path.is_file()
        assert workbook_path.suffix == ".xlsx"
        return None, {
            "well_info": {"name": "SYN-01"},
            "daily_report": {"report_date": date(2026, 1, 2), "depth_2400": 1234.5},
            "metadata": {"review_matrix": []},
        }

    result = prepare_import(
        str(source),
        route=route_file,
        template_matcher=lambda _sheets: None,
        extract_file=extract_file,
        meaningful=has_meaningful_canonical_data,
    )

    assert result.ok, str(result.error)
    assert len(calls) == 1
    converted_path, _kwargs = calls[0]
    assert not converted_path.exists(), "the converted temporary workbook must be removed after extraction"
    assert result.extracted["well_info"]["name"] == "SYN-01"
    provenance = result.import_report["source_provenance"]
    assert provenance["file_name"] == source.name
    assert provenance["size_bytes"] == source.stat().st_size
    assert provenance["sha256"]
    assert result.import_report["source_provenance"]["route"] == "csv"


def test_csv_conversion_does_not_modify_the_source_file(tmp_path):
    source = tmp_path / "source.csv"
    original = b"Well Name,Report Date\r\nSYN-02,2026-02-03\r\n"
    source.write_bytes(original)

    def extract_file(_workbook_path, **_kwargs):
        return None, {
            "well_info": {"name": "SYN-02"},
            "daily_report": {"report_date": date(2026, 2, 3)},
        }

    result = prepare_import(
        str(source), route=route_file, template_matcher=lambda _sheets: None,
        extract_file=extract_file, meaningful=has_meaningful_canonical_data,
    )

    assert result.ok, str(result.error)
    assert source.read_bytes() == original


def test_csv_uses_generic_excel_extraction_and_keeps_source_provenance_for_review(tmp_path):
    from core.ddr_import_service import DDRImportService

    source = tmp_path / "survey.csv"
    source.write_text("MD,INC,AZI\n100,1.2,45.0\n200,2.3,46.0\n", encoding="utf-8")
    service = DDRImportService()
    result = prepare_import(
        str(source), route=route_file, template_matcher=service._auto_match_template,
        extract_file=service.extract_file, meaningful=has_meaningful_canonical_data,
    )

    assert result.ok, str(result.error)
    assert len(result.extracted["surveys"]) == 2
    review_rows = result.extracted["metadata"]["review_matrix"]
    assert len(review_rows) == 6
    assert all(row["decision"] == "REVIEW" for row in review_rows)
    assert all(row["file"] == source.name for row in review_rows)
    assert result.extracted["metadata"]["csv_conversion"] == {"encoding": "utf-8-sig", "rows": 3}
    raw_ir = result.extracted["metadata"]["raw_ir"]
    assert raw_ir["source_file"] == str(source)
    assert all(cell["location"]["file"] == str(source) for cell in raw_ir["cell_values"])
    assert result.import_report["source_provenance"]["route"] == "csv"
    assert result.import_report["source_provenance"]["file_name"] == source.name


def test_csv_basename_does_not_change_generic_report_date_mapping(tmp_path):
    """A CSV filename must remain provenance, not become a hidden section profile."""
    from core.ddr_import_service import DDRImportService

    content = """Report Date,Well Name,Report Number
2026-01-02,SYN-01,7
"""
    service = DDRImportService()
    results = {}
    for filename in ("ddr.csv", "summary.csv"):
        source = tmp_path / filename
        source.write_text(content, encoding="utf-8")
        result = prepare_import(
            str(source), route=route_file, template_matcher=service._auto_match_template,
            extract_file=service.extract_file, meaningful=has_meaningful_canonical_data,
        )
        assert result.ok, str(result.error)
        results[filename] = result

    ddr, summary = results["ddr.csv"], results["summary.csv"]
    for result in (ddr, summary):
        metadata = result.extracted["metadata"]
        assert metadata["template_version"] == "generic-ir"
        assert metadata.get("profile") is None
        assert (result.extracted.get("daily_report") or {}).get("report_date") == "2026-01-02"
        assert (result.extracted.get("daily_report") or {}).get("report_date_source") == "label_scan"
        raw_ir = metadata["raw_ir"]
        assert raw_ir["source_file"]
        assert {cell["location"]["sheet"] for cell in raw_ir["cell_values"]} == {"Imported"}

    assert ddr.import_report["source_provenance"]["file_name"] == "ddr.csv"
    assert summary.import_report["source_provenance"]["file_name"] == "summary.csv"
    assert ddr.extracted["metadata"]["raw_ir"]["source_file"].endswith("ddr.csv")
    assert summary.extracted["metadata"]["raw_ir"]["source_file"].endswith("summary.csv")


def test_selected_report_profile_aliases_are_applied_to_excel_and_csv(tmp_path):
    """Saved company aliases must reach the deterministic spreadsheet importer."""
    from core.ddr_import_service import DDRImportService
    from core.ddr_report_profiles import ReportProfile

    csv_source = tmp_path / "company-survey.csv"
    csv_source.write_text(
        "Measured Hole Depth,Inclination Angle,Azimuth Angle\n100,1.2,45.0\n200,2.3,46.0\n",
        encoding="utf-8",
    )
    from openpyxl import Workbook
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Survey Data"
    for row in [
        ["Measured Hole Depth", "Inclination Angle", "Azimuth Angle"],
        [100, 1.2, 45.0],
        [200, 2.3, 46.0],
    ]:
        sheet.append(row)
    xlsx_source = tmp_path / "company-survey.xlsx"
    workbook.save(xlsx_source)
    workbook.close()
    profile = ReportProfile(
        key="company-x-survey", version=1, name="Company X survey", operator="Company X",
        report_format="survey", aliases={
            "Measured Hole Depth": "survey.md",
            "Inclination Angle": "survey.inc",
            "Azimuth Angle": "survey.azi",
        },
    )
    service = DDRImportService()
    for source in (csv_source, xlsx_source):
        result = prepare_import(
            str(source), profile=profile, route=route_file,
            template_matcher=service._auto_match_template,
            extract_file=service.extract_file, meaningful=has_meaningful_canonical_data,
        )

        assert result.ok, str(result.error)
        assert [(row["md"], row["inc"], row["azi"]) for row in result.extracted["surveys"]] == [
            (100.0, 1.2, 45.0), (200.0, 2.3, 46.0),
        ]
        profile_info = result.extracted["metadata"]["profile"]
        assert profile_info["key"] == "company-x-survey"
        assert {mapping["field"] for mapping in profile_info["mappings"]} == {
            "survey.md", "survey.inc", "survey.azi",
        }
