"""Core recent-report reader uses the canonical section-first scope."""
from datetime import time

from core.analysis_evidence import AnalysisScope, SCOPE_SECTION, recent_report_rows
from core.database import DailyReport, TimeLog24H


def test_recent_report_rows_are_section_first_and_preserve_unknown_depth():
    from tests.test_section_daily_progress import _session_with_reports

    session, well_id, _original_id, stale_bore_id, section_id, _other_section_id = _session_with_reports()
    try:
        selected = session.query(DailyReport).filter_by(report_number=2).one()
        session.add(TimeLog24H(
            report_id=selected.id, time_from=time(0), time_to=time(6), duration=6,
            main_code="DRL", is_npt=False,
        ))
        session.commit()
        scope = AnalysisScope(
            well_id=well_id, wellbore_id=stale_bore_id, section_id=section_id,
            level=SCOPE_SECTION,
        )
        rows = recent_report_rows(session, scope, limit=10)
        assert [row[0].isoformat() for row in rows] == [
            "2026-01-04", "2026-01-03", "2026-01-03", "2026-01-02", "2026-01-01",
        ]
        assert rows[3][3] == "DRL"
        assert rows[0][2] == 150.0
        assert recent_report_rows(session, scope, limit=0) == []
    finally:
        session.close()
