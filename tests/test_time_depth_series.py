"""W12 time/depth series is scoped and does not bridge unknown observations."""
from datetime import date

from core.analysis_evidence import AnalysisScope, SCOPE_SECTION, SCOPE_WELL, STATE_AMBIGUOUS, time_depth_series


def test_section_time_depth_gain_requires_consecutive_unambiguous_depths():
    from tests.test_section_daily_progress import _session_with_reports

    session, well_id, _original_id, stale_bore_id, selected_section_id, _other_section_id = _session_with_reports()
    try:
        rows = time_depth_series(session, AnalysisScope(
            well_id=well_id, wellbore_id=stale_bore_id, section_id=selected_section_id,
            level=SCOPE_SECTION,
        ))
        assert rows[0]["date"] == date(2026, 1, 1)
        assert rows[0]["depth"] == 100.0
        assert rows[0]["gain"] is None
        assert rows[1]["depth"] == 120.0
        assert rows[1]["gain"] == 20.0
        assert rows[2]["state"] == STATE_AMBIGUOUS
        assert rows[2]["depth"] is None and rows[2]["gain"] is None
        final_row = next(row for row in rows if row["date"] == date(2026, 1, 4))
        assert final_row["depth"] == 150.0
        assert final_row["gain"] is None  # previous date is ambiguous
    finally:
        session.close()


def test_whole_well_same_date_conflicts_are_ambiguous_not_chosen():
    from tests.test_section_daily_progress import _session_with_reports

    session, well_id, _original_id, _stale_bore_id, _selected_section_id, _other_section_id = _session_with_reports()
    try:
        rows = time_depth_series(session, AnalysisScope(well_id=well_id, level=SCOPE_WELL))
        same_date = [row for row in rows if row["date"] == date(2026, 1, 2)]
        assert len(same_date) == 3
        assert all(row["state"] == STATE_AMBIGUOUS for row in same_date)
        assert all(row["depth"] is None and row["gain"] is None for row in same_date)
    finally:
        session.close()
