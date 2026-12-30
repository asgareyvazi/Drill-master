"""Section-first daily depth aggregation preserves unknowns and ambiguity."""
from dataclasses import replace
from datetime import date, time

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from core.analysis_evidence import (
    STATE_AMBIGUOUS,
    STATE_MISSING,
    STATE_NOT_ASSESSED,
    STATE_VALUE,
    export_section_daily_csv,
    filter_section_daily_points,
    section_daily_progress,
)
from core.database import Base, Company, DailyReport, Project, Section, TimeLog24H, Well, Wellbore


def _session_with_reports():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False, autocommit=False)()
    company = Company(name="Daily Scope Co", code="DSC")
    session.add(company)
    session.flush()
    project = Project(name="Daily Scope Project", code="DSP", company_id=company.id)
    session.add(project)
    session.flush()
    well = Well(name="Daily Scope Well", code="DSW", project_id=project.id)
    session.add(well)
    session.flush()
    original = Wellbore(well_id=well.id, name="Original", wellbore_type="original")
    sidetrack = Wellbore(well_id=well.id, name="Sidetrack", wellbore_type="sidetrack")
    session.add_all([original, sidetrack])
    session.flush()
    sec_a = Section(well_id=well.id, wellbore_id=original.id, name="12-1/4 in")
    sec_b = Section(well_id=well.id, wellbore_id=sidetrack.id, name="8-1/2 in")
    session.add_all([sec_a, sec_b])
    session.flush()
    reports = [
        DailyReport(well_id=well.id, wellbore_id=original.id, section_id=sec_a.id,
                    report_number=1, report_date=date(2026, 1, 1), depth_2400=100.0),
        DailyReport(well_id=well.id, wellbore_id=original.id, section_id=sec_a.id,
                    report_number=2, report_date=date(2026, 1, 2), depth_2400=120.0),
        DailyReport(well_id=well.id, wellbore_id=sidetrack.id, section_id=sec_b.id,
                    report_number=3, report_date=date(2026, 1, 2), depth_2400=500.0),
        DailyReport(well_id=well.id, wellbore_id=None, section_id=None,
                    report_number=4, report_date=date(2026, 1, 2), depth_2400=0.0),
        DailyReport(well_id=well.id, wellbore_id=None, section_id=None,
                    report_number=5, report_date=date(2026, 1, 3), depth_2400=None),
        DailyReport(well_id=well.id, wellbore_id=original.id, section_id=sec_a.id,
                    report_number=6, report_date=date(2026, 1, 3), depth_2400=130.0),
        DailyReport(well_id=well.id, wellbore_id=original.id, section_id=sec_a.id,
                    report_number=7, report_date=date(2026, 1, 3), depth_2400=131.0),
        DailyReport(well_id=well.id, wellbore_id=original.id, section_id=sec_a.id,
                    report_number=8, report_date=date(2026, 1, 4), depth_2400=150.0),
    ]
    session.add_all(reports)
    session.commit()
    return session, well.id, original.id, sidetrack.id, sec_a.id, sec_b.id


def test_daily_points_are_grouped_per_section_and_include_unknown_bucket():
    session, well_id, _orig_id, _sidetrack_id, sec_a_id, sec_b_id = _session_with_reports()
    try:
        points = section_daily_progress(session, well_id)
        alpha = [p for p in points if p.section_id == sec_a_id]
        beta = [p for p in points if p.section_id == sec_b_id]
        unknown = [p for p in points if p.section_id is None]
        assert [(p.date, p.cumulative_depth_m, p.depth_state) for p in alpha[:2]] == [
            (date(2026, 1, 1), 100.0, STATE_VALUE),
            (date(2026, 1, 2), 120.0, STATE_VALUE),
        ]
        assert alpha[1].daily_gain_m == 20.0
        assert alpha[2].depth_state == STATE_AMBIGUOUS
        assert alpha[2].daily_gain_m is None
        assert alpha[3].gain_state == STATE_NOT_ASSESSED
        assert beta[0].cumulative_depth_m == 500.0
        assert len(unknown) == 2
        assert unknown[0].section_name == "Unknown / unassigned section"
        assert unknown[0].cumulative_depth_m == 0.0  # explicit zero remains a value
        assert unknown[1].depth_state == STATE_MISSING
    finally:
        session.close()


def test_selected_section_overrides_stale_wellbore_and_date_filter_is_inclusive():
    session, well_id, _orig_id, stale_bore_id, selected_id, _other_id = _session_with_reports()
    try:
        points = section_daily_progress(
            session, well_id, section_id=selected_id, wellbore_id=stale_bore_id,
            start=date(2026, 1, 2), end=date(2026, 1, 3),
        )
        assert [p.section_id for p in points] == [selected_id, selected_id]
        assert [p.date for p in points] == [date(2026, 1, 2), date(2026, 1, 3)]
        assert points[1].depth_state == STATE_AMBIGUOUS
        filtered = filter_section_daily_points(
            points, depth_states={STATE_AMBIGUOUS}, search="conflicting")
        assert len(filtered) == 1 and filtered[0].date == date(2026, 1, 3)
    finally:
        session.close()


def test_section_filter_does_not_fall_back_to_other_scope():
    session, well_id, _orig_id, _sidetrack_id, sec_a_id, _sec_b_id = _session_with_reports()
    try:
        assert section_daily_progress(session, well_id, section_id=999999) == []
        rows = section_daily_progress(session, well_id, section_id=sec_a_id, start=date(2030, 1, 1))
        assert rows == []
    finally:
        session.close()


def test_unknown_bucket_filter_and_csv_keep_nulls_blank_and_escape_formulas(tmp_path):
    session, well_id, _orig_id, _sidetrack_id, _sec_a_id, _sec_b_id = _session_with_reports()
    try:
        points = section_daily_progress(session, well_id)
        unknown = filter_section_daily_points(points, section_unknown=True)
        assert len(unknown) == 2
        path = tmp_path / "section-depth.csv"
        points_for_export = [replace(unknown[0], section_name="=SUM(1,1)"), unknown[1]]
        assert export_section_daily_csv(path, points_for_export, {"scope": "well"}) == 2
        text = path.read_text(encoding="utf-8")
        assert "'=SUM(1,1)" in text  # neutralized spreadsheet formula
        assert "Unknown / unassigned section" in text or "=SUM" in text
        assert "0.0" in text
        assert ",,,missing,not recorded" in text  # missing depth is an empty cell
    finally:
        session.close()


def test_status_npt_and_contractor_filters_do_not_infer_absence():
    session, well_id, _orig_id, _sidetrack_id, _sec_a_id, _sec_b_id = _session_with_reports()
    try:
        first = session.query(DailyReport).filter_by(report_number=1).one()
        second = session.query(DailyReport).filter_by(report_number=2).one()
        first.status = "Approved"
        second.status = "Submitted"
        session.add_all([
            TimeLog24H(report_id=first.id, time_from=time(0), time_to=time(1), duration=1,
                       is_npt=True, contractor="Rig Contractor"),
            TimeLog24H(report_id=second.id, time_from=time(1), time_to=time(2), duration=1,
                       is_npt=False, contractor="Mud Company"),
        ])
        session.commit()
        points = section_daily_progress(session, well_id)
        npt_rows = filter_section_daily_points(
            points, report_status="Approved", npt_state="yes", contractor="rig contractor")
        assert len(npt_rows) == 1
        assert npt_rows[0].contractors == ("Rig Contractor",)
        productive_rows = filter_section_daily_points(points, npt_state="no", contractor="Mud Company")
        assert len(productive_rows) == 1
        # No time-log rows are unknown, not proof of productive/no-NPT time.
        unknown_rows = [point for point in points if point.section_id is None]
        assert unknown_rows and all(point.npt_state == "unknown" for point in unknown_rows)
    finally:
        session.close()
