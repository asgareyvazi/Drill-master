"""Core daily-card reader preserves report ownership and refuses ambiguous latest rows."""
from datetime import date, time

from core.analysis_evidence import AnalysisScope, SCOPE_SECTION, today_report_data
from core.database import DailyReport, DrillingParameters, MudReport, TimeLog24H


def _fixture():
    from tests.test_section_daily_progress import _session_with_reports

    return _session_with_reports()


def test_today_reader_uses_selected_report_and_linked_child_rows():
    session, well_id, _original_id, _bore_id, section_id, _other_section_id = _fixture()
    try:
        report = session.query(DailyReport).filter_by(report_number=1).one()
        session.add_all([
            TimeLog24H(report_id=report.id, time_from=time(0), time_to=time(6), duration=6,
                       is_npt=True, main_code="NPT"),
            DrillingParameters(well_id=well_id, report_id=report.id, report_date=report.report_date,
                               avg_rop=12, wob_min=20, wob_max=40, rpm_min=50, rpm_max=70),
            MudReport(well_id=well_id, report_id=report.id, report_date=report.report_date, mw=10.5),
        ])
        session.commit()
        scope = AnalysisScope(well_id=well_id, section_id=section_id,
                              report_id=report.id, level=SCOPE_SECTION)
        values = today_report_data(session, scope)
        assert values["depth"] == 100.0
        assert values["rop"] == 12
        assert values["hours"] == 6
        assert values["npt_hours"] == 6
        assert values["mud_weight"] == 10.5
        assert values["wob"] == 30
        assert values["rpm"] == 60
        assert values["torque"] is None
    finally:
        session.close()


def test_today_reader_allows_only_single_well_date_legacy_children():
    session, well_id, _original_id, _bore_id, section_id, _other_section_id = _fixture()
    try:
        report = session.query(DailyReport).filter_by(report_number=1).one()
        session.add_all([
            DrillingParameters(well_id=well_id, report_date=report.report_date, report_id=None,
                               avg_rop=7.5),
            MudReport(well_id=well_id, report_date=report.report_date, report_id=None, mw=9.8),
        ])
        session.commit()
        scope = AnalysisScope(well_id=well_id, section_id=section_id,
                              report_id=report.id, level=SCOPE_SECTION)
        values = today_report_data(session, scope)
        assert values["rop"] == 7.5
        assert values["mud_weight"] == 9.8
    finally:
        session.close()


def test_today_reader_does_not_choose_between_latest_reports():
    session, well_id, original_id, _bore_id, section_id, _other_section_id = _fixture()
    try:
        session.add_all([
            DailyReport(well_id=well_id, wellbore_id=original_id, section_id=section_id,
                        report_number=9, report_date=date(2026, 1, 5), depth_2400=140),
            DailyReport(well_id=well_id, wellbore_id=original_id, section_id=section_id,
                        report_number=10, report_date=date(2026, 1, 5), depth_2400=141),
        ])
        session.commit()
        scope = AnalysisScope(well_id=well_id, section_id=section_id, level=SCOPE_SECTION)
        assert today_report_data(session, scope) is None
    finally:
        session.close()
