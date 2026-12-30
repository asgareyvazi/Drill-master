"""Canonical NPT reader is section-first and reads one coherent denominator."""
from datetime import time

from core.analysis_evidence import AnalysisScope, SCOPE_SECTION
from core.npt_metrics import load_npt_filter_summary, load_scope_npt_summary
from core.database import DailyReport, TimeLog24H


def test_filter_npt_summary_keeps_report_and_section_filters_in_core():
    from tests.test_section_daily_progress import _session_with_reports

    session, well_id, _original_id, _bore_id, _section_a, section_b = _session_with_reports()
    try:
        selected = session.query(DailyReport).filter_by(report_number=1).one()
        other = session.query(DailyReport).filter_by(report_number=3).one()
        session.add_all([
            TimeLog24H(report_id=selected.id, time_from=time(0), time_to=time(1), duration=1.0,
                       is_npt=True, main_code="NPT-SELECTED"),
            TimeLog24H(report_id=other.id, time_from=time(0), time_to=time(2), duration=2.0,
                       is_npt=True, main_code="NPT-OTHER"),
        ])
        session.commit()
        report_result = load_npt_filter_summary(session, well_id, report_id=selected.id)
        assert report_result["total_hours"] == 1.0
        assert [row["category"] for row in report_result["entries"]] == ["NPT-SELECTED"]
        section_result = load_npt_filter_summary(session, well_id, section_id=section_b)
        assert section_result["total_hours"] == 2.0
        assert [row["category"] for row in section_result["entries"]] == ["NPT-OTHER"]
    finally:
        session.close()


def test_section_npt_summary_ignores_stale_bore_and_other_bore_time_logs():
    from tests.test_section_daily_progress import _session_with_reports

    session, well_id, _original_id, stale_bore_id, selected_section_id, _other_section_id = _session_with_reports()
    try:
        selected = session.query(DailyReport).filter_by(report_number=1).one()
        other = session.query(DailyReport).filter_by(report_number=3).one()
        session.add_all([
            TimeLog24H(report_id=selected.id, time_from=time(0), time_to=time(1), duration=1.0,
                       is_npt=True, main_code="NPT-SELECTED", contractor="Selected Contractor"),
            TimeLog24H(report_id=other.id, time_from=time(0), time_to=time(4), duration=4.0,
                       is_npt=True, main_code="NPT-OTHER", contractor="Other Contractor"),
        ])
        session.commit()
        scope = AnalysisScope(
            well_id=well_id,
            wellbore_id=stale_bore_id,  # intentionally conflicts with the selected section
            section_id=selected_section_id,
            level=SCOPE_SECTION,
        )
        result = load_scope_npt_summary(session, scope)
        assert len(result["entries"]) == 1
        assert result["entries"][0]["category"] == "NPT-SELECTED"
        assert result["entries"][0]["contractor"] == "Selected Contractor"
        assert result["total_npt"] == 1.0
        assert result["total_hours"] == 1.0
        assert result["report_dates"] == 4  # all four report dates in the selected section
    finally:
        session.close()
