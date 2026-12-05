"""PF R-18: the EOWR integrates a read-only workspace snapshot and stored P9 cases in every format.

Synthetic database only. Stability profiles are plotted from the frozen stored points; the report never re-runs P9.
The package retains the PDF, Excel, per-sheet CSV bundle and JSON EOWR alongside its existing audited parts.
"""
from __future__ import annotations

import csv
import json
import os
import zipfile
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets  # noqa: E402

from core import eowr_sections, report_engine, report_provenance, wellbore_stability as ws, well_package  # noqa: E402
from tests.test_m70_integrity import _open, _seed  # noqa: E402

BASE = {"tvd_m": 3000.0, "sv_mpa": 69.0, "shmax_mpa": 60.0, "shmin_mpa": 48.0, "pp_mpa": 30.0,
        "ucs_mpa": 40.0, "friction_angle_deg": 30.0, "tensile_mpa": 5.0, "poisson": 0.25}
PROFILE = [dict(BASE), {**BASE, "tvd_m": 3500.0},
           {**BASE, "tvd_m": 3800.0, "ucs_mpa": ""},
           {**BASE, "tvd_m": 4000.0, "ucs_mpa": 0.0, "friction_angle_deg": 20.0}]


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def world(tmp_path, monkeypatch, app):
    manager = _open(tmp_path / "r18.sqlite", tmp_path, monkeypatch)
    ids = _seed(manager)
    well_id, wellbore_id = ids["A"]
    other_well_id, other_bore_id = ids["B"]
    single = ws.evaluate(BASE)
    profile = ws.evaluate_profile(PROFILE)
    assert single.success and profile.success
    single_case = ws.save_case(manager, single, name="SYN single-depth case", well_id=well_id,
                               wellbore_id=wellbore_id)
    profile_case = ws.save_profile_case(manager, profile, name="SYN saved profile", well_id=well_id,
                                        wellbore_id=wellbore_id)
    leak = ws.save_case(manager, single, name="SYN other-well case", well_id=other_well_id,
                        wellbore_id=other_bore_id)
    out = tmp_path / "package"
    out.mkdir()
    yield {"db": manager, "well": well_id, "bore": wellbore_id, "other": other_well_id,
           "single": single_case["id"], "profile": profile_case["id"], "leak": leak["id"], "out": out}
    manager.close()


def _manifest_sections(payload):
    return {row["section"]: row for row in payload["provenance"]["sections"]}


def _saved_case_state(db, case_ids):
    from core.database import CalculationCase

    with db.session_scope() as session:
        rows = session.query(CalculationCase).filter(CalculationCase.id.in_(case_ids)).all()
        return {row.id: (json.dumps(row.inputs, sort_keys=True), json.dumps(row.results, sort_keys=True), row.note)
                for row in rows}


def _forbid_recalculation(*_args, **_kwargs):
    pytest.fail("EOWR must report stored stability results without recalculating them")


def _package_request(world, folder="R18"):
    return well_package.PackageRequest(well_id=world["well"], target_dir=str(world["out"] / folder),
                                       generated_by="synthetic test", include_pdf=True)


@pytest.mark.parametrize(("window_open", "expected"), [
    (True, "Stored window open"), (False, "Stored window closed"), (None, "Stored window unknown"),
])
def test_stored_window_open_closed_and_unknown_states_remain_distinct(window_open, expected):
    case = {"inputs": {"tvd_m": {"value": 2500.0}}, "results": {
        "window_lower_sg": {"value": 1.1}, "window_upper_sg": {"value": 1.5},
        "window_open": {"value": window_open},
    }}
    _kind, summary, readable = eowr_sections._case_summary(case)
    assert readable and expected in summary


def test_unavailable_profile_sheets_keep_query_failed_and_unreadable_states():
    failed = {"wellbore_stability_query_status": "query-failed", "wellbore_stability_cases": None}
    assert eowr_sections.stability_profile_sheet_status(failed, []) == (
        "QUERY_FAILED", "stored stability-case query failed; profile data is not assessed")

    unreadable = {"wellbore_stability_query_status": "available", "wellbore_stability_cases": [{
        "id": 12, "inputs": {"profile_rows": {"value": [{"tvd_m": 1000}]}},
        "results": {"points": {"value": "corrupt stored payload"}},
    }]}
    assert eowr_sections.stability_profile_sheet_status(unreadable, []) == (
        "NOT_RENDERED", "one or more stored stability cases are unreadable; see the case status above")


def test_eowr_html_pdf_excel_csv_and_json_share_the_integrated_sections(world, tmp_path, monkeypatch):
    saved_before = _saved_case_state(world["db"], (world["single"], world["profile"]))
    monkeypatch.setattr(ws, "evaluate", _forbid_recalculation)
    monkeypatch.setattr(ws, "evaluate_profile", _forbid_recalculation)
    engine = report_engine.EOWRReportEngine(world["db"])
    html_path = tmp_path / "eowr.html"
    assert engine.generate(world["well"], str(html_path), "html")
    text = html_path.read_text(encoding="utf-8")
    assert "18. Well workspace summary" in text and "19. Stored wellbore-stability cases" in text
    assert "SYN single-depth case" in text and "SYN saved profile" in text
    assert "SYN other-well case" not in text and "not recalculated" in text
    assert "Row 3: MISSING" in text and "not evaluated, not plotted" in text
    assert "data:image/png;base64," in text
    html_sections = {item["section"]: item for item in engine.last_provenance["sections"]}
    assert html_sections["18. Well workspace summary"]["status"] == "INCLUDED"
    assert html_sections["19. Stored wellbore-stability cases"]["status"] == "INCLUDED"
    assert html_sections["19. Stored wellbore-stability cases"]["rows"] == 2

    pdf_path = tmp_path / "eowr.pdf"
    assert engine.generate(world["well"], str(pdf_path), "pdf")
    assert pdf_path.read_bytes().startswith(b"%PDF-") and pdf_path.stat().st_size > 1000

    xlsx_path = tmp_path / "eowr.xlsx"
    assert engine.generate(world["well"], str(xlsx_path), "excel")
    from openpyxl import load_workbook

    workbook = load_workbook(xlsx_path)
    assert {"Well Workspace", "Wellbore Stability", "Stability Depth Profile", "Stability Profile Inputs"} <= \
        set(workbook.sheetnames)
    chart = workbook["Stability Depth Profile"]._charts[0]
    assert chart.display_blanks == "gap" and chart.visible_cells_only is False
    assert len(chart.series) >= 2
    assert all(series.graphicalProperties.line.noFill for series in chart.series[:-1])
    window_series = chart.series[-1]
    assert window_series.marker.symbol == "circle" and window_series.marker.size == 2
    assert window_series.marker.graphicalProperties.noFill and window_series.marker.graphicalProperties.line.noFill
    assert not window_series.graphicalProperties.line.noFill
    profile_sheet = workbook["Stability Depth Profile"]
    chart_data = workbook["Stability Chart Data"]
    assert chart_data.sheet_state == "hidden"
    window_tvd = [chart_data.cell(row, 2).value for row in range(2, 8)]
    assert window_tvd == [3000.0, 3000.0, None, 3500.0, 3500.0, None]
    assert workbook["Wellbore Stability"].max_row == 3
    assert profile_sheet.max_row == 4
    profile_inputs = list(workbook["Stability Profile Inputs"].iter_rows(values_only=True))
    assert len(profile_inputs) == 5 and profile_inputs[3][2] == 3  # missing UCS row remains in frozen inputs
    input_columns = {name: index for index, name in enumerate(profile_inputs[0])}
    assert profile_inputs[3][input_columns["Row status"]] == "MISSING"
    assert "ucs_mpa" in profile_inputs[3][input_columns["Status detail"]]
    provenance_values = [cell.value for row in workbook["Provenance"].iter_rows() for cell in row]
    assert any(str(value).startswith("19. Stored wellbore-stability cases: INCLUDED, 2 row(s)")
               for value in provenance_values)
    workbook.close()

    csv_path = tmp_path / "eowr.csv"
    assert engine.generate(world["well"], str(csv_path), "csv")
    csv_sheets = sorted(path.name for path in tmp_path.glob("eowr_*.csv"))
    assert "eowr_Well_Workspace.csv" in csv_sheets
    assert "eowr_Wellbore_Stability.csv" in csv_sheets
    assert "eowr_Stability_Depth_Profile.csv" in csv_sheets
    with open(tmp_path / "eowr_Stability_Depth_Profile.csv", encoding="utf-8-sig", newline="") as handle:
        profile_csv = list(csv.reader(handle))
    assert any("4000" in row for row in profile_csv)  # stored closed-window point remains explicit
    assert not any("Window bar MW (chart data)" in row for row in profile_csv)
    with open(tmp_path / "eowr_Stability_Profile_Inputs.csv", encoding="utf-8-sig", newline="") as handle:
        input_csv = list(csv.reader(handle))
    assert any("MISSING" in row and any("ucs_mpa" in cell for cell in row) for row in input_csv)

    json_path = tmp_path / "eowr.json"
    assert engine.generate(world["well"], str(json_path), "json")
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert payload["format"] == "DrillMaster report JSON v1" and payload["kind"] == "eowr"
    assert payload["report_data"]["well_workspace_areas"]
    cases = payload["report_data"]["wellbore_stability_cases"]
    assert {case["id"] for case in cases} == {world["single"], world["profile"]}
    profile_case = next(case for case in cases if case["id"] == world["profile"])
    assert len(profile_case["results"]["points"]["value"]) == 3
    assert profile_case["inputs"]["profile_rows"]["value"][2]["ucs_mpa"] == ""
    sections = _manifest_sections(payload)
    assert sections["18. Well workspace summary"]["status"] == "INCLUDED"
    assert sections["19. Stored wellbore-stability cases"]["status"] == "INCLUDED"
    assert any("stored wellbore-stability case method" in item for item in payload["provenance"]["methods"])
    assert _saved_case_state(world["db"], (world["single"], world["profile"])) == saved_before


def test_end_of_well_package_hashes_r18_formats_and_keeps_the_profile_plot_data(world, monkeypatch):
    saved_before = _saved_case_state(world["db"], (world["single"], world["profile"]))
    collect_calls, provenance_calls = [], []
    collect = report_engine.EOWRReportEngine._collect_data
    build_provenance = report_provenance.build

    def counted_collect(self, well_id, period=None):
        collect_calls.append((well_id, period))
        return collect(self, well_id, period)

    def counted_provenance(*args, **kwargs):
        provenance_calls.append((args, kwargs))
        return build_provenance(*args, **kwargs)

    monkeypatch.setattr(report_engine.EOWRReportEngine, "_collect_data", counted_collect)
    monkeypatch.setattr(report_provenance, "build", counted_provenance)
    monkeypatch.setattr(ws, "evaluate", _forbid_recalculation)
    monkeypatch.setattr(ws, "evaluate_profile", _forbid_recalculation)
    result = well_package.build_package(world["db"], _package_request(world))
    assert collect_calls == [(world["well"], None)]  # every EOWR format reuses one data snapshot
    assert len(provenance_calls) == 1                 # a single provenance snapshot is shared as well
    parts = {part.key: part for part in result.parts}
    assert all(parts[key].status == well_package.INCLUDED
               for key in ("eowr_html", "eowr_pdf", "eowr_excel", "eowr_csv", "eowr_json"))
    html = Path(result.partial_dir, "eowr.html").read_text(encoding="utf-8")
    assert "SYN saved profile" in html and "data:image/png;base64," in html
    assert Path(result.partial_dir, "eowr.pdf").read_bytes().startswith(b"%PDF-")
    assert json.loads(Path(result.partial_dir, "eowr.json").read_text(encoding="utf-8"))["kind"] == "eowr"
    with zipfile.ZipFile(Path(result.partial_dir, "eowr_csv.zip")) as archive:
        names = set(archive.namelist())
        assert "eowr_Well_Workspace.csv" in names and "eowr_Stability_Depth_Profile.csv" in names
        assert "SYN saved profile" in archive.read("eowr_Wellbore_Stability.csv").decode("utf-8-sig")
    manifest_parts = {part["key"]: part for part in result.manifest["parts"]}
    assert all(manifest_parts[key]["sha256"] for key in ("eowr_html", "eowr_pdf", "eowr_excel", "eowr_csv",
                                                            "eowr_json"))
    assert well_package.file_sha256(Path(result.partial_dir, "eowr.xlsx")) == manifest_parts["eowr_excel"]["sha256"]
    final = well_package.finalize_package(world["db"], result)
    verified = well_package.verify_package(final, world["db"])
    assert verified.ok and verified.checked == 10
    assert _saved_case_state(world["db"], (world["single"], world["profile"])) == saved_before


def test_failed_eowr_format_is_incomplete_and_cannot_verify(world, monkeypatch):
    generate_snapshot = report_engine.EOWRReportEngine.generate_snapshot

    def fail_json(self, snapshot, output_path, format="pdf"):
        if format == "json":
            return False
        return generate_snapshot(self, snapshot, output_path, format)

    monkeypatch.setattr(report_engine.EOWRReportEngine, "generate_snapshot", fail_json)
    result = well_package.build_package(world["db"], _package_request(world, folder="FailedR18"))
    parts = {part.key: part for part in result.parts}
    assert parts["eowr_json"].status == well_package.FAILED and not parts["eowr_json"].sha256
    assert result.status == well_package.INCOMPLETE
    final = well_package.finalize_package(world["db"], result)
    verification = well_package.verify_package(final, world["db"])
    assert not verification.ok and "failed part: eowr_json" in verification.problems
