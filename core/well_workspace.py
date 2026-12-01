"""Phase 2: the well workspace overview — one read-only summary of everything a well holds, with status.

``overview(db, well_id)`` returns one :class:`Area` per data area of the selected well (sections, daily reports,
survey, architecture, directional plans, stored calculations, data quality, linked documents, operational programs).
Each area states what exists, a status and the screen that owns it:

* ``OK``        - data present and nothing flagged;
* ``ATTENTION`` - data present but something needs review (validation errors, survey stations not frozen as a
  revision, results whose source revision changed, data-quality errors, open review items);
* ``EMPTY``     - nothing recorded yet (never shown as zero quality: it is simply absent).

Read-only: counts and the existing services (``source_freshness``, ``data_quality_workspace``) only. Nothing is
recalculated or written. ``target`` names the main-window attribute of the owning tab (or ``data_quality`` for the
Data Quality Workspace dialog), so the overview can navigate there.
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
                    "wellbore_schematic_tab")
    last = revs.order_by(d.WellArchitectureRevision.revision.desc()).first()
    checks = _validation(last.validation_json)
    errors, warnings = len(checks.get("errors") or []), len(checks.get("warnings") or [])
    state = ATTENTION if errors else OK
    return Area("architecture", "Well architecture", state,
                f"{n} revision(s); newest revision {last.revision}: {last.component_count} component(s), "
                f"{errors} validation error(s), {warnings} warning(s)", "wellbore_schematic_tab")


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
    counts = sf.summary(sf.assess_many(db, entries))
    changed, missing = counts[sf.SOURCE_CHANGED], counts[sf.SOURCE_MISSING]
    scope = "" if total <= FRESHNESS_SCAN_LIMIT else f" (sources checked for the newest {len(entries)})"
    summary = (f"{total} result(s); source changed: {changed}, source missing: {missing}, current: "
               f"{counts[sf.CURRENT]}, not linked: {counts[sf.NOT_LINKED]}{scope}")
    return Area("calculations", "Stored calculations", ATTENTION if changed or missing else OK, summary,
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
                    f"{info['count']} program(s) ({statuses}); every calculation reference is current",
                    "procedure_widget")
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
        areas = [fn(session, d, well_id) for fn in (_sections, _reports, _survey, _architecture, _plans)]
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
