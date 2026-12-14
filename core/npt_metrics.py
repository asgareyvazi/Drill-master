"""Shared NPT aggregation over time-log rows (no Qt, no DB writes).

Single source of truth for NPT list/summary used by Planning (NPT report)
and Analysis. Both tabs must show the same numbers for the same scope.
"""
from __future__ import annotations

from core.analysis_evidence import UNCLASSIFIED_NPT
from core.engineering.result import EngineeringError, optional_number
from core.operational_time import summarize_time_logs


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
        except EngineeringError:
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
