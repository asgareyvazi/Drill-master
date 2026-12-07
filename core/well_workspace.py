"""Phase 2: the read-only well workspace overview, with status and actionable navigation.

``overview(db, well_id)`` returns 13 areas from actual records: sections, daily reports, survey, architecture,
casing/tubular runs, BHA/drillstring/bit, drilling fluids/mud reports, formation data, directional plans, linked
documents, stored calculations, data quality, and operational programs. Each area has a state, summary, and owning
screen. The overview never writes or recalculates.

Calculation-source freshness is checked for at most the newest 2,000 history entries; the summary reports exactly
how many older entries were not checked and points to paginated Calculation History, where every record remains
accessible. Revision assessment loads only referenced revision rows and uses database aggregates for newer-source
coverage; it does not materialise every revision of a well. The service includes supported survey/architecture
references, M130/M133 frozen DDR source checks, and structured calculation-case lineage where a content-identity
contract exists. It is not a scan of every engineering input: legacy, typed, unsupported, or incomplete source
identities remain NOT LINKED and are shown for review.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

OK = "OK"
ATTENTION = "ATTENTION"
EMPTY = "EMPTY"
FRESHNESS_SCAN_LIMIT = 2000          # newest stored results whose sources are checked for the overview


@dataclass(frozen=True)
class Area:
    key: str
    title: str
    state: str
    summary: str
    target: str


def _date(value) -> str:
    return value.strftime("%Y-%m-%d") if value is not None and hasattr(value, "strftime") else "—"


def _validation(raw: Optional[str]) -> Dict[str, List[Any]]:
    try:
        data = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {"errors": ["the stored validation result is unreadable"], "warnings": []}
    return data if isinstance(data, dict) else {"errors": [], "warnings": []}


def _sections(session, d, well_id: int) -> Area:
    n = session.query(d.Section).filter(d.Section.well_id == well_id).count()
    return Area("sections", "Hole sections", OK if n else EMPTY,
                f"{n} section(s)" if n else "No hole section defined yet.", "section_data_tab")


def _reports(session, d, well_id: int) -> Area:
    q = session.query(d.DailyReport).filter(d.DailyReport.well_id == well_id)
    n = q.count()
    if not n:
        return Area("daily_reports", "Daily reports", EMPTY, "No daily report yet.", "daily_report_tab")
    last = q.order_by(d.DailyReport.report_date.desc(), d.DailyReport.id.desc()).first()
    return Area("daily_reports", "Daily reports", OK, f"{n} report(s); latest {_date(last.report_date)}",
                "daily_report_tab")


def _survey(session, d, well_id: int) -> Area:
    revs = session.query(d.SurveyRevision).filter(d.SurveyRevision.well_id == well_id)
    n = revs.count()
    live = session.query(d.SurveyPoint).filter(d.SurveyPoint.well_id == well_id).count()
    if not n and not live:
        return Area("survey", "Survey", EMPTY, "No survey stations or revisions.", "trajectory_widget")
    if not n:
        return Area("survey", "Survey", ATTENTION,
                    f"{live} survey station(s) in daily reports, not yet frozen as a survey revision: calculations "
                    "cannot reference them reproducibly.", "trajectory_widget")
    last = revs.order_by(d.SurveyRevision.revision.desc()).first()
    return Area("survey", "Survey", OK,
                f"{n} revision(s); newest revision {last.revision} ({last.station_count} stations, "
                f"{last.azimuth_reference or 'reference not declared'}, datum {last.depth_datum or 'not declared'}, "
                f"{_date(last.created_at)})", "trajectory_widget")


def _architecture(session, d, well_id: int) -> Area:
    revs = session.query(d.WellArchitectureRevision).filter(d.WellArchitectureRevision.well_id == well_id)
    n = revs.count()
    if not n:
        return Area("architecture", "Well architecture", EMPTY, "No architecture revision saved.",
                    "wellbore_schematic_tab::Architecture")
    last = revs.order_by(d.WellArchitectureRevision.revision.desc()).first()
    checks = _validation(last.validation_json)
    errors, warnings = len(checks.get("errors") or []), len(checks.get("warnings") or [])
    state = ATTENTION if errors else OK
    return Area("architecture", "Well architecture", state,
                f"{n} revision(s); newest revision {last.revision}: {last.component_count} component(s), "
                f"{errors} validation error(s), {warnings} warning(s)", "wellbore_schematic_tab::Architecture")


def _casing_runs(session, d, well_id: int) -> Area:
    reports = session.query(d.CasingReport).filter(d.CasingReport.well_id == well_id)
    report_count = reports.count()
    latest_report = reports.order_by(d.CasingReport.report_date.desc(), d.CasingReport.id.desc()).first()
    designs = session.query(d.CasingCalculationRecord).filter(d.CasingCalculationRecord.well_id == well_id).count()
    architecture = session.query(d.WellArchitectureRevision).filter(
        d.WellArchitectureRevision.well_id == well_id).order_by(d.WellArchitectureRevision.revision.desc()).first()
    if not report_count and not designs and architecture is None:
        return Area("casing_runs", "Casing & tubulars", EMPTY,
                    "No casing report, casing calculation or architecture revision.", "section_data_tab::Casing Report")

    details = [f"{report_count} casing report(s)", f"{designs} casing calculation(s)"]
    state = OK
    if latest_report is not None:
        details.append(f"latest report {_date(latest_report.report_date)}")
    if architecture is not None:
        try:
            components = json.loads(architecture.components_json)
            from core import well_architecture as wa

            if wa.components_sha256(components) != architecture.components_sha256:
                raise ValueError("component hash mismatch")
            strings = sum(1 for item in components if item.get("kind") in wa.STRINGS)
            details.append(f"architecture rev {architecture.revision}: {strings} string(s)")
        except (TypeError, ValueError, AttributeError):
            state = ATTENTION
            details.append(f"architecture rev {architecture.revision} could not be verified")
    return Area("casing_runs", "Casing & tubulars", state, "; ".join(details), "section_data_tab::Casing Report")


def _bha_drillstring(session, d, well_id: int) -> Area:
    bha = session.query(d.BHAReport).filter(d.BHAReport.well_id == well_id)
    bits = session.query(d.BitReport).filter(d.BitReport.well_id == well_id)
    equipment = session.query(d.DownholeEquipment).filter(d.DownholeEquipment.well_id == well_id)
    bha_count, bit_count, equipment_count = bha.count(), bits.count(), equipment.count()
    if not bha_count and not bit_count and not equipment_count:
        return Area("bha", "BHA, drillstring & bit", EMPTY,
                    "No BHA, bit or downhole-equipment record.", "downhole_tab::BHA")
    latest = bha.order_by(d.BHAReport.created_at.desc(), d.BHAReport.id.desc()).first() if bha_count else None
    summary = f"{bha_count} BHA report(s); {bit_count} bit record(s); {equipment_count} downhole-equipment record(s)"
    if latest is not None:
        summary += f"; latest BHA {latest.bha_name!r} ({_date(latest.created_at)})"
    return Area("bha", "BHA, drillstring & bit", OK, summary, "downhole_tab::BHA")


def _drilling_fluids(session, d, well_id: int) -> Area:
    reports = session.query(d.MudReport).filter(d.MudReport.well_id == well_id)
    n = reports.count()
    if not n:
        return Area("fluids", "Drilling fluids & mud reports", EMPTY,
                    "No daily mud/fluid sample recorded.", "drilling_report_tab::Mud Report")
    latest = reports.order_by(d.MudReport.report_date.desc(), d.MudReport.id.desc()).first()
    values = [(label, getattr(latest, field)) for label, field in (("MW", "mw"), ("PV", "pv"), ("YP", "yp"))]
    measured = [f"{label} {value:g}" for label, value in values if value is not None]
    missing = [label for label, value in values if value is None]
    summary = f"{n} mud report(s); latest {_date(latest.report_date)}"
    if measured:
        summary += "; recorded " + ", ".join(measured) + " (stored values; see report for units)"
    if missing:
        summary += "; not recorded: " + ", ".join(missing)
    state = ATTENTION if not measured else OK
    return Area("fluids", "Drilling fluids & mud reports", state, summary, "drilling_report_tab::Mud Report")


def _formations(session, d, well_id: int) -> Area:
    reports = session.query(d.FormationReport).filter(d.FormationReport.well_id == well_id)
    rows = reports.order_by(d.FormationReport.created_at.desc(), d.FormationReport.id.desc()).all()
    revision = session.query(d.WellArchitectureRevision).filter(
        d.WellArchitectureRevision.well_id == well_id).order_by(d.WellArchitectureRevision.revision.desc()).first()
    named = 0
    for row in rows:
        data = row.formations_json
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except (TypeError, ValueError):
                data = None
        if isinstance(data, list):
            named += sum(1 for item in data if isinstance(item, dict) and str(item.get("name") or "").strip())
    architecture_intervals = 0
    architecture_invalid = False
    if revision is not None:
        try:
            components = json.loads(revision.components_json)
            from core import well_architecture as wa

            if wa.components_sha256(components) == revision.components_sha256:
                architecture_intervals = sum(1 for item in components if item.get("kind") == "formation")
            else:
                architecture_invalid = True
        except (TypeError, ValueError, AttributeError):
            architecture_invalid = True
    count = len(rows)
    if not count and not architecture_intervals and not architecture_invalid:
        return Area("formations", "Formation data", EMPTY, "No formation report or architecture interval.",
                    "downhole_tab::Formation Evaluation")
    state = ATTENTION if architecture_invalid else OK
    summary = f"{count} formation report(s); {named} named interval(s) in reports"
    if architecture_intervals:
        summary += f"; {architecture_intervals} interval(s) in the newest architecture"
    if architecture_invalid:
        summary += f"; architecture rev {revision.revision} could not be verified"
    if count and named == 0 and not architecture_intervals:
        state = ATTENTION
        summary += "; no named formation interval is available to inspect"
    return Area("formations", "Formation data", state, summary, "downhole_tab::Formation Evaluation")


def _plans(session, d, well_id: int) -> Area:
    n = session.query(d.DirectionalPlanRevision).filter(d.DirectionalPlanRevision.well_id == well_id).count()
    return Area("plans", "Directional plans", OK if n else EMPTY,
                f"{n} plan revision(s)" if n else "No directional plan saved.", "trajectory_widget")


def _documents(session, d, well_id: int) -> Area:
    n = session.query(d.DocumentLink).filter(d.DocumentLink.well_id == well_id).count()
    return Area("documents", "Linked documents", OK if n else EMPTY,
                f"{n} document link(s)" if n else "No library document linked to this well.", "documents_tab")


def _calculations(db, well_id: int) -> Area:
    from core import calculation_history as ch
    from core import source_freshness as sf

    total = ch.count_history(db, well_id=well_id)
    if not total:
        return Area("calculations", "Stored calculations", EMPTY, "No stored calculation for this well.",
                    "calculation_history_tab")
    entries = ch.load_history(db, well_id=well_id, limit=FRESHNESS_SCAN_LIMIT)
    freshness = sf.assess_many(db, entries)
    counts = sf.summary(freshness)
    findings = {state: counts[state] for state in
                (sf.SOURCE_CHANGED, sf.SOURCE_REPLACED, sf.SOURCE_FOREIGN, sf.SOURCE_MISSING)}
    older_unchecked = max(0, total - len(entries))
    needs_review = any(findings.values()) or counts[sf.NOT_LINKED] > 0 or older_unchecked > 0
    if older_unchecked:
        coverage = (f"overview freshness checked {len(entries)} of {total}; {older_unchecked} older result(s) "
                    "not checked here—open paginated Calculation History to access and review every record")
    else:
        coverage = f"overview freshness checked all {len(entries)} result(s)"
    summary = (f"{total} result(s); source changed: {findings[sf.SOURCE_CHANGED]}, "
               f"source replaced: {findings[sf.SOURCE_REPLACED]}, source foreign: {findings[sf.SOURCE_FOREIGN]}, "
               f"source missing: {findings[sf.SOURCE_MISSING]}, current: {counts[sf.CURRENT]}, "
               f"not linked: {counts[sf.NOT_LINKED]}; {coverage}")
    return Area("calculations", "Stored calculations", ATTENTION if needs_review else OK, summary,
                "calculation_history_tab")


def _quality(db, well_id: int) -> Area:
    from core import data_quality_workspace as dq

    issues = dq.collect(db, well_id)
    if not issues:
        return Area("data_quality", "Data quality", OK, "No record-level issue found.", "data_quality")
    errors = sum(1 for i in issues if i.severity == dq.ERROR)
    by_category = ", ".join(f"{k}: {v}" for k, v in dq.counts(issues).items() if v)
    return Area("data_quality", "Data quality", ATTENTION,
                f"{len(issues)} issue(s), {errors} error(s) — {by_category}", "data_quality")


def _programs(db, well_id: int) -> Area:
    """Phase 16: operational programs, flagged when a program relies on a calculation that is no longer current."""
    from core import procedure_program as pp

    info = pp.program_reference_summary(db, well_id)
    if not info["count"]:
        return Area("programs", "Operational programs", EMPTY, "No revisioned program for this well.",
                    "procedure_widget")
    statuses = ", ".join(f"{k}: {v}" for k, v in sorted(info["by_status"].items()))
    if not info["blocked"]:
        return Area("programs", "Operational programs", OK,
                    f"{info['count']} program(s) ({statuses}); no known blocking calculation-reference finding "
                    "(unassessed sources remain warnings)", "procedure_widget")
    worst = "; ".join(f"{b['title']!r} r{b['revision']} {b['status']}: {'/'.join(b['states'])}"
                      for b in info["blocked"][:3])
    more = f" (+{len(info['blocked']) - 3} more)" if len(info["blocked"]) > 3 else ""
    return Area("programs", "Operational programs", ATTENTION,
                f"{info['count']} program(s) ({statuses}); {len(info['blocked'])} rely on a calculation that is "
                f"not current — {worst}{more}", "procedure_widget")


def overview(db, well_id: Optional[int]) -> List[Area]:
    """Every area of the well in a fixed order (an empty list when no well is selected)."""
    if db is None or well_id is None:
        return []
    from core import database as d

    with db.session_scope() as session:
        areas = [fn(session, d, well_id) for fn in (
            _sections, _reports, _survey, _architecture, _casing_runs, _bha_drillstring, _drilling_fluids,
            _formations, _plans)]
        documents = _documents(session, d, well_id)
    return areas + [_calculations(db, well_id), _quality(db, well_id), documents, _programs(db, well_id)]


def headline(areas: List[Area]) -> str:
    attention = [a.title for a in areas if a.state == ATTENTION]
    empty = sum(1 for a in areas if a.state == EMPTY)
    if not areas:
        return "Select a well to see its workspace."
    if attention:
        return f"Needs review: {', '.join(attention)}. {empty} area(s) empty."
    return f"Nothing flagged. {empty} area(s) empty."
