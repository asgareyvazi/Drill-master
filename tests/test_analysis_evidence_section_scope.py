"""Section scope is authoritative over a stale wellbore selection."""
from datetime import date, datetime, time

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from core.analysis_evidence import (
    AnalysisScope,
    SCOPE_SECTION,
    SCOPE_WELL,
    count_scope_reports,
    load_npt_inputs,
    load_activity_time_logs,
    load_report_rop_rows,
    load_rop_rows,
    milestone_inputs,
    section_milestone_rows,
    scoped_params_query,
    scoped_reports_query,
)
from core.actual_vs_plan import (
    delete_plan_activity, load_fact_progress_rows, load_well_plan_inputs,
)
from core.mud_records import load_mud_plot_rows
from core.database import (
    Base,
    Company,
    DailyReport,
    DrillingParameters,
    Project,
    Section,
    TimeLog24H,
    PlannedActivity,
    WellPlan,
    MudReport,
    Well,
    Wellbore,
)


def _session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def _section_fixture(session):
    company = Company(name="Scope Co", code="SCOPE")
    session.add(company)
    session.flush()
    project = Project(name="Scope Project", code="SP", company_id=company.id)
    session.add(project)
    session.flush()
    well = Well(name="Scope Well", code="SW", project_id=project.id)
    session.add(well)
    session.flush()
    orig = Wellbore(well_id=well.id, name="Original", wellbore_type="original")
    session.add(orig)
    session.flush()
    sidetrack = Wellbore(
        well_id=well.id, name="ST-1", wellbore_type="sidetrack",
        parent_wellbore_id=orig.id, kickoff_md=1000,
    )
    session.add(sidetrack)
    session.flush()
    original_section = Section(
        well_id=well.id, wellbore_id=orig.id, name="Original section",
        depth_from=0, depth_to=1000,
    )
    selected_section = Section(
        well_id=well.id, wellbore_id=sidetrack.id, name="Selected section",
        depth_from=1000, depth_to=2000, planned_days=3,
    )
    session.add_all([original_section, selected_section])
    session.flush()
    original_report = DailyReport(
        well_id=well.id, wellbore_id=orig.id, section_id=original_section.id,
        report_number=1, report_date=date(2026, 1, 1), depth_2400=1000, rop_meter=11,
    )
    selected_report = DailyReport(
        well_id=well.id, wellbore_id=sidetrack.id, section_id=selected_section.id,
        report_number=2, report_date=date(2026, 1, 2), depth_2400=1500, rop_meter=22,
    )
    session.add_all([original_report, selected_report])
    session.flush()
    session.add_all([
        DrillingParameters(well_id=well.id, report_id=original_report.id,
                           report_date=original_report.report_date, avg_rop=10),
        DrillingParameters(well_id=well.id, report_id=selected_report.id,
                           report_date=selected_report.report_date, avg_rop=50),
        TimeLog24H(report_id=original_report.id, time_from=time(0), time_to=time(1),
                   duration=1, is_npt=True, main_code="NPT-ORIG"),
        TimeLog24H(report_id=selected_report.id, time_from=time(0), time_to=time(2),
                   duration=2, is_npt=True, main_code="NPT-SECTION"),
    ])
    session.commit()
    return well.id, orig.id, selected_section.id, selected_report.id


def test_section_scope_overrides_stale_wellbore_for_reports_params_and_npt():
    session = _session()
    try:
        well_id, orig_id, section_id, report_id = _section_fixture(session)
        scope = AnalysisScope(
            well_id=well_id,
            wellbore_id=orig_id,  # deliberately conflicts with selected section's bore
            section_id=section_id,
            level=SCOPE_SECTION,
        )

        reports = scoped_reports_query(session, scope).all()
        params = scoped_params_query(session, scope).all()
        assert count_scope_reports(session, scope) == 1
        assert count_scope_reports(session, AnalysisScope(well_id=well_id, level=SCOPE_WELL)) == 2
        npt_reports, npt_logs = load_npt_inputs(session, scope)
        well_logs = load_activity_time_logs(session, well_id)
        section_logs = load_activity_time_logs(
            session, well_id, section_id=section_id, report_id=report_id)
        assert len(section_logs) == 1
        assert len(well_logs) >= len(section_logs)
        params_rows = load_rop_rows(session, scope)
        header_rop_rows = load_report_rop_rows(session, scope)

        assert [row.id for row in reports] == [report_id]
        assert [row.avg_rop for row in params] == [50]
        assert [row["report_id"] for row in npt_reports] == [report_id]
        assert [row["code"] for row in npt_logs] == ["NPT-SECTION"]
        assert [row["rop"] for row in params_rows] == [50]
        assert [row["report_id"] for row in header_rop_rows] == [report_id]
        assert [row["rop"] for row in header_rop_rows] == [22]
        planning_rows = section_milestone_rows(session, well_id)
        selected_rows = section_milestone_rows(
            session, well_id, section_id=section_id, wellbore_id=orig_id)
        assert section_id in [row["section_id"] for row in planning_rows]
        assert selected_rows == [next(row for row in planning_rows if row["section_id"] == section_id)]
        assert selected_rows[0]["fact_days"] == 2 / 24
        assert selected_rows[0]["plan_days"] == 3
        milestones = milestone_inputs(session, scope)
        assert milestones[0] == "sections"
        assert milestones[1] == ["Selected section"]
        assert milestones[2] == [2 / 24]
        assert milestones[3] == [3]
        assert milestone_inputs(session, AnalysisScope(
            well_id=well_id, section_id=999999, level=SCOPE_SECTION)) == ("none",)
        assert scope.label() == f"Well #{well_id} / Section #{section_id}"
        from core.actual_vs_plan import section_actual_vs_plan
        plan = section_actual_vs_plan(session, well_id, section_id)
        assert plan["depth"]["actual"] == 500
        assert plan["depth"]["planned"] == 1000
        assert plan["hours"]["actual"] == 2
        assert plan["hours"]["planned"] == 72
    finally:
        session.close()


def test_planning_fact_and_plan_inputs_are_plain_and_section_filtered():
    session = _session()
    try:
        well_id, _orig_id, section_id, _report_id = _section_fixture(session)
        other_section = session.query(Section).filter(
            Section.well_id == well_id, Section.id != section_id
        ).one()
        plan = WellPlan(well_id=well_id, plan_name="Plan", is_active=True,
                        planned_final_depth=2100)
        session.add(plan)
        session.flush()
        session.add_all([
            PlannedActivity(
                well_id=well_id, section_id=section_id, plan_id=plan.id,
                activity_name="Selected activity", planned_start=datetime(2026, 1, 2),
                planned_end=datetime(2026, 1, 3), planned_depth_from=1500,
                planned_depth_to=None,
            ),
            PlannedActivity(
                well_id=well_id, section_id=other_section.id, plan_id=plan.id,
                activity_name="Other activity", planned_start=datetime(2026, 1, 1),
                planned_end=datetime(2026, 1, 2), planned_depth_from=0,
                planned_depth_to=1000,
            ),
        ])
        session.commit()

        all_fact = load_fact_progress_rows(session, well_id)
        scoped_fact = load_fact_progress_rows(session, well_id, section_id)
        assert len(all_fact) == 2
        assert [row["depth_2400"] for row in scoped_fact] == [1500]
        assert scoped_fact[0]["report_date"] == date(2026, 1, 2)

        all_plan = load_well_plan_inputs(session, well_id)
        scoped_plan = load_well_plan_inputs(session, well_id, section_id)
        assert all_plan["planned_final_depth"] == 2100
        assert [row["activity_name"] for row in all_plan["activities"]] == [
            "Other activity", "Selected activity"]
        assert scoped_plan["planned_final_depth"] is None
        assert [row["activity_name"] for row in scoped_plan["activities"]] == [
            "Selected activity"]
        assert scoped_plan["activities"][0]["planned_depth_to"] is None
        assert scoped_plan["activities"][0]["section_name"] == "Selected section"
        activity_id = scoped_plan["activities"][0]["id"]
        assert delete_plan_activity(session, activity_id, well_id + 1) is False
        assert delete_plan_activity(session, activity_id, well_id) is True
        assert session.get(PlannedActivity, activity_id) is None
    finally:
        session.close()


def test_mud_plot_reader_returns_ordered_plain_values_without_filling_missing():
    session = _session()
    try:
        well_id, _orig_id, _section_id, report_id = _section_fixture(session)
        report = session.query(DailyReport).filter_by(id=report_id).one()
        earlier = session.query(DailyReport).filter(
            DailyReport.well_id == well_id, DailyReport.id != report_id
        ).one()
        session.add_all([
            MudReport(well_id=well_id, report_id=report.id, report_date=report.report_date,
                      mw=10.5, pv=None, ph=9.0),
            MudReport(well_id=well_id, report_id=earlier.id, report_date=earlier.report_date,
                      mw=10.0, pv=20.0, ph=None),
        ])
        session.commit()
        rows = load_mud_plot_rows(session, well_id)
        assert [row["mw"] for row in rows] == [10.0, 10.5]
        assert [row["depth"] for row in rows] == [1000, 1500]
        assert rows[0]["ph"] is None
        assert rows[1]["pv"] is None
    finally:
        session.close()


def test_wellbore_scope_remains_distinct_when_no_section_selected():
    session = _session()
    try:
        well_id, orig_id, _section_id, _report_id = _section_fixture(session)
        scope = AnalysisScope(well_id=well_id, wellbore_id=orig_id, level=SCOPE_WELL)
        reports = scoped_reports_query(session, scope).all()
        assert len(reports) == 1
        assert reports[0].wellbore_id == orig_id
    finally:
        session.close()
