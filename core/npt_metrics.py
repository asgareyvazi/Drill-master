"""Shared NPT aggregation over time-log rows (no Qt, no DB writes).

Single source of truth for NPT list/summary used by Planning (NPT report)
and Analysis. Both tabs must show the same numbers for the same scope.
"""
from __future__ import annotations

from core.analysis_evidence import UNCLASSIFIED_NPT
from core.engineering.result import EngineeringError, optional_number
from core.operational_time import summarize_time_logs


def _summarize_report_query(session, reports):
    """Shared NPT reads for a SQL report scope (query owner stays in core)."""
    from core.database import DailyReport, TimeLog24H

    report_ids = reports.with_entities(DailyReport.id)
    npt_rows = (session.query(TimeLog24H, DailyReport)
                .join(DailyReport, DailyReport.id == TimeLog24H.report_id)
                .filter(DailyReport.id.in_(report_ids), TimeLog24H.is_npt.is_(True))
                .order_by(DailyReport.report_date, TimeLog24H.time_from, TimeLog24H.id).all())
    all_time_logs = session.query(TimeLog24H).filter(TimeLog24H.report_id.in_(report_ids)).all()
    return summarize_npt_rows(all_time_logs, npt_rows)


def load_npt_filter_summary(session, well_id: int, *, report_id=None, section_id=None):
    """Read the Planning NPT summary for optional report/section filters."""
    from core.database import DailyReport

    reports = session.query(DailyReport).filter(DailyReport.well_id == well_id)
    if report_id is not None:
        reports = reports.filter(DailyReport.id == report_id)
    if section_id is not None:
        reports = reports.filter(DailyReport.section_id == section_id)
    return _summarize_report_query(session, reports)


def load_scope_npt_summary(session, scope):
    """Read and summarize NPT within the canonical AnalysisScope.

    The same report-id query supplies the NPT rows, recorded-time denominator,
    and daily coverage, so a section or bore cannot borrow another scope's
    contractor, duration, or denominator.
    """
    from core.analysis_evidence import (
        npt_coverage_summary,
        npt_daily_series,
        load_npt_inputs,
        scoped_reports_query,
    )
    summary = _summarize_report_query(session, scoped_reports_query(session, scope))
    days = npt_daily_series(*load_npt_inputs(session, scope))
    summary.update({
        "report_dates": len({point.date for point in days}),
        "coverage": npt_coverage_summary(days),
        "days": days,
    })
    return summary


def collect_npt_entries(rows, *, include_non_npt: bool = False):
    """Build NPT entry dicts from (TimeLog24H, DailyReport) rows.

    - duration None is preserved as None (unknown), never coerced to 0.0.
    - missing category is normalized to UNCLASSIFIED_NPT.
    - only rows with is_npt True are included unless include_non_npt=True.
    """
    entries = []
    unknown_count = 0
    categories = {}
    for log, report in rows:
        if not include_non_npt and log.is_npt is not True:
            continue
        try:
            hours = optional_number(getattr(log, "duration", None), "duration")
        except EngineeringError:  # silent-ok: invalid duration remains unknown; this row is excluded from numeric totals
            hours = None
        if hours is not None and hours < 0:
            hours = None
        category = (getattr(log, "main_code", None) or "").strip() or UNCLASSIFIED_NPT
        if hours is None:
            unknown_count += 1
            categories.setdefault(category, None)
        else:
            categories[category] = (categories.get(category) or 0.0) + float(hours)
        entries.append({
            "date": getattr(report, "report_date", None),
            "from": getattr(log, "time_from", None),
            "to": getattr(log, "time_to", None),
            "hours": hours,
            "category": category,
            "description": getattr(log, "activity_description", None) or "",
            "sub_category": getattr(log, "sub_code", None) or "",
            "contractor": getattr(log, "contractor", None) or "Unknown",
            "main_phase": getattr(log, "main_phase", None) or "Unknown",
            "report_id": getattr(report, "id", None),
            "log_id": getattr(log, "id", None),
        })
    return entries, categories, unknown_count


def summarize_npt_rows(all_time_logs, npt_rows):
    """Return a normalized NPT summary dict.

    ``all_time_logs`` is the scope's time logs (for total/npt percent denominator).
    ``npt_rows`` is the scope's (TimeLog24H, DailyReport) rows (may include non-NPT;
    filtering happens inside collect_npt_entries).
    """
    metrics = summarize_time_logs(all_time_logs)
    entries, categories, unknown_count = collect_npt_entries(npt_rows)
    unique_dates = len({e["date"] for e in entries if e.get("date") is not None})
    daily_avg = (metrics["npt_hours"] / unique_dates
                 if unique_dates > 0 and metrics.get("npt_hours") is not None else None)
    return {
        "entries": entries,
        "categories": categories,
        "total_npt": metrics["npt_hours"],
        "npt_percentage": metrics["npt_percent"],
        "total_hours": metrics["total_hours"],
        "productive_hours": metrics.get("productive_hours"),
        "known_npt_hours": metrics.get("known_npt_hours"),
        "unknown_npt_count": unknown_count,
        "daily_average": daily_avg,
        "report_dates": unique_dates,
    }
