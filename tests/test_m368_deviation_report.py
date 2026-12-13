"""R-4 dedicated plan-vs-actual report from a frozen M368 revision pair (synthetic fixture only)."""
from __future__ import annotations

import pytest

from core import survey_plan_deviation as spd


def _result():
    snapshot = {
        "well_id": 7,
        "survey": {"id": 101, "revision": 4, "stations_sha256": "a" * 64,
                   "stations": [{"md": 0.0, "inc": 0.0, "azi": 0.0, "north": 0.0, "east": 0.0, "tvd": 0.0}]},
        "plan": {"id": 202, "plan_key": "SYN-PLAN", "name": "SYN & plan", "revision": 3,
                 "result_sha256": "b" * 64, "tie_in_survey_revision_id": 101,
                 "tie_in_md": 0.0, "stations": [], "targets": []},
        "references": {"azimuth_reference": "grid", "depth_datum": "RKB"},
        "unit": "m", "tolerance_m": None,
    }
    result = {
        "status": spd.COMPUTED, "label": spd.LABEL, "method": spd.METHOD_ID,
        "method_version": spd.METHOD_VERSION,
        "rows": [{"md": 1000.0, "plan_md": 999.5, "distance_m": 0.6, "high_m": None, "right_m": None,
                   "tvd_difference_m": -0.2, "status": spd.NO_TOLERANCE, "position_note": "",
                   "frame_note": "high side and right are undefined"}],
        "targets": [{"name": "SYN <T1>", "status": spd.NO_RADIUS, "distance_m": 0.6, "radius_m": None,
                     "closest_md": 999.5, "reason": "No radius was recorded."}],
        "tolerance_m": None, "tie_in_md": 500.0, "above_tie_in": 1, "max_distance_m": 0.6,
        "max_distance_md": 1000.0, "outside": 0, "snapshot": snapshot,
        "snapshot_sha256": spd.snapshot_sha256(snapshot),
    }
    result["result_payload_sha256"] = spd.result_payload_sha256(result)
    return result


def test_html_report_names_exact_selected_revisions_hashes_and_screening_limits():
    document = spd.render_html_report(_result())
    assert "Survey revision" in document and "record #101 — revision 4" in document
    assert "SYN-PLAN" in document and "revision 3" in document
    assert "a" * 64 in document and "b" * 64 in document
    assert "NOT DECLARED; no within/outside judgement" in document
    assert spd.LABEL in document
    assert "unsigned" in document.casefold() and "not an engineering approval" in document.casefold()
    assert "SYN &amp; plan" in document and "SYN &lt;T1&gt;" in document
    assert "no positional uncertainty" in spd.LABEL.casefold()


def test_html_report_refuses_changed_frozen_snapshot_and_unassessed_results():
    altered = _result()
    altered["snapshot"]["survey"]["stations_sha256"] = "c" * 64
    with pytest.raises(spd.IntegrityError, match="snapshot does not match"):
        spd.render_html_report(altered)
    with pytest.raises(spd.DeviationError, match="nothing to report"):
        spd.render_html_report({"status": spd.NOT_ASSESSED, "reason": "synthetic mismatch"})


def test_html_report_refuses_tampered_display_rows_even_when_source_snapshot_is_unchanged():
    altered = _result()
    altered["rows"][0]["distance_m"] += 0.4
    with pytest.raises(spd.IntegrityError, match="displayed deviation rows"):
        spd.render_html_report(altered)


def test_html_export_writes_the_frozen_report_without_database_access(tmp_path):
    path = tmp_path / "synthetic_plan_vs_actual.html"
    written = spd.export_html_report(_result(), str(path))
    assert written == str(path)
    payload = path.read_text(encoding="utf-8")
    assert payload.startswith("<!doctype html>")
    assert "Frozen comparison snapshot SHA-256" in payload
