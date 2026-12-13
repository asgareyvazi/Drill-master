"""M571-M575: read-only integrity sweep: re-check every stored record of ONE well with the current methods.

``calculation_history.recalculate_entry`` re-checks one record. The sweep applies it to every history record of the
selected well (calculation cases with replay adapters, engine snapshots, survey revisions, architecture revisions,
trajectory comparisons, directional plans) and aggregates the verdicts. Nothing is written: no recalculation is
stored, no record is repaired, no status is changed.

* Well isolation: records are loaded with the well filter. Any loaded record whose ``well_id`` differs is NOT
  re-checked and is reported as ISOLATION_BREACH, never folded into the counts of the well.
* Verdicts are those of ``recalculate_entry`` (e.g. MATCH, MISMATCH, METHOD_CHANGED, NOT_REPRODUCIBLE,
  UNREADABLE). A record that raises is UNREADABLE (``recalculate_entry`` never raises). The sweep invents no status.
* Bounded: at most ``limit`` records (newest first); a larger history is reported as TRUNCATED with the total.
* M676-M678 (finding F-2: the 500 cap silently left the OLDEST records unchecked): every report states its
  coverage - the newest-first range checked, how many newer / older records were NOT checked, and the per-source
  totals. ``offset`` re-checks a later page; ``sweep_all`` pages through the whole history and reports
  ``CHANGED_DURING_SWEEP`` when the record count moved while it ran (coverage is then not guaranteed).
  ``export_csv`` / ``export_html`` write the report for manual review with the coverage statement at the top.
* The report (rows + counts) carries the sweep version, well, time and a SHA-256 of the canonical rows. The HTML
  rendering escapes every stored text.
"""
from __future__ import annotations

import hashlib
import html
import json
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

SWEEP_VERSION = "M571 well integrity sweep v1"
ISOLATION_BREACH = "ISOLATION_BREACH"
DEFAULT_LIMIT = 500
OK_STATUSES = ("MATCH", "VERIFIED")


def _source_totals(db, well_id: int, sources=None) -> Dict[str, int]:
    from core import calculation_history as ch

    names = list(sources) if sources else [ch._source_of(model, adapt) for model, adapt in ch._adapters()]
    return {name: ch.count_history(db, well_id=int(well_id), sources=[name]) for name in names}


def sweep(db, well_id: int, *, limit: int = DEFAULT_LIMIT, sources=None, offset: int = 0,
          progress: Optional[Callable[[int, int], bool]] = None) -> Dict[str, Any]:
    """Re-check the well's records; ``progress(done, total)`` may return False to stop (reported as CANCELLED)."""
    from core import calculation_history as ch

    if not well_id:
        raise ValueError("select a well first")
    if int(offset) < 0 or int(limit) < 1:
        raise ValueError("offset must be >= 0 and limit >= 1")
    total = ch.count_history(db, well_id=int(well_id), sources=sources)
    entries = ch.load_history(db, well_id=int(well_id), sources=sources, limit=int(limit), offset=int(offset))
    rows: List[Dict[str, Any]] = []
    cancelled = False
    for i, entry in enumerate(entries, 1):
        base = {"key": entry.key, "source": entry.source, "record_id": entry.record_id, "well_id": entry.well_id,
                "name": entry.name, "method": entry.method, "version": entry.version}
        if entry.well_id != int(well_id):
            rows.append({**base, "status": ISOLATION_BREACH, "method_matches": None,
                         "detail": f"record belongs to well {entry.well_id}; not re-checked"})
        else:
            outcome = ch.recalculate_entry(entry, db=db)
            rows.append({**base, "status": str(outcome.get("status") or "UNREADABLE"),
                         "method_matches": outcome.get("method_matches"),
                         "detail": str(outcome.get("detail") or "")[:500]})
        if progress is not None and progress(i, len(entries)) is False:
            cancelled = True
            break
    counts: Dict[str, int] = {}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    canonical = json.dumps([[r["key"], r["status"], r["method_matches"], r["version"]] for r in rows],
                           sort_keys=True, default=str)
    attention = [r for r in rows if r["status"] not in OK_STATUSES]
    checked_by_source: Dict[str, int] = {}
    for row in rows:
        checked_by_source[row["source"]] = checked_by_source.get(row["source"], 0) + 1
    totals = _source_totals(db, well_id, sources)
    coverage = [{"source": name, "total": n, "checked": checked_by_source.get(name, 0)}
                for name, n in totals.items() if n or checked_by_source.get(name)]
    return {"version": SWEEP_VERSION, "well_id": int(well_id), "checked": len(rows), "total": total,
            "offset": int(offset), "unchecked_newer": min(int(offset), total),
            "unchecked_older": max(0, total - int(offset) - len(rows)),
            "truncated": total > len(entries),
            "cancelled": cancelled, "changed_during_sweep": False,
            "counts": counts, "rows": rows, "coverage": coverage,
            "attention": len(attention), "isolation_breaches": counts.get(ISOLATION_BREACH, 0),
            "rows_sha256": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}


def sweep_all(db, well_id: int, *, page: int = DEFAULT_LIMIT, sources=None, max_records: int = 100_000,
              progress: Optional[Callable[[int, int], bool]] = None) -> Dict[str, Any]:
    """M677: page through the WHOLE history (newest first) and merge the pages into one report."""
    from core import calculation_history as ch

    if not well_id:
        raise ValueError("select a well first")
    start_total = ch.count_history(db, well_id=int(well_id), sources=sources)
    goal = min(start_total, int(max_records))
    rows: List[Dict[str, Any]] = []
    cancelled = False
    while len(rows) < goal:
        done_before = len(rows)

        def relay(done, _total, base=done_before):
            return progress(base + done, goal) if progress is not None else True

        part = sweep(db, well_id, limit=min(int(page), goal - len(rows)), sources=sources, offset=len(rows),
                     progress=relay)
        rows.extend(part["rows"])
        if part["cancelled"] or not part["rows"]:
            cancelled = part["cancelled"]
            break
    end_total = ch.count_history(db, well_id=int(well_id), sources=sources)
    report = _merge(db, well_id, rows, total=end_total, cancelled=cancelled, sources=sources)
    report["changed_during_sweep"] = end_total != start_total
    report["record_cap"] = int(max_records)
    return report


def _merge(db, well_id, rows, *, total, cancelled, sources) -> Dict[str, Any]:
    counts: Dict[str, int] = {}
    by_source: Dict[str, int] = {}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
        by_source[row["source"]] = by_source.get(row["source"], 0) + 1
    canonical = json.dumps([[r["key"], r["status"], r["method_matches"], r["version"]] for r in rows],
                           sort_keys=True, default=str)
    totals = _source_totals(db, well_id, sources)
    return {"version": SWEEP_VERSION, "well_id": int(well_id), "checked": len(rows), "total": total, "offset": 0,
            "unchecked_newer": 0, "unchecked_older": max(0, total - len(rows)), "truncated": total > len(rows),
            "cancelled": cancelled, "changed_during_sweep": False, "counts": counts, "rows": rows,
            "coverage": [{"source": n, "total": t, "checked": by_source.get(n, 0)} for n, t in totals.items()
                         if t or by_source.get(n)],
            "attention": sum(1 for r in rows if r["status"] not in OK_STATUSES),
            "isolation_breaches": counts.get(ISOLATION_BREACH, 0),
            "rows_sha256": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}


def coverage_statement(report: Dict[str, Any]) -> str:
    """M678: plain statement of what was and was NOT re-checked (finding F-2)."""
    first = report.get("offset", 0) + 1 if report["checked"] else 0
    last = report.get("offset", 0) + report["checked"]
    parts = [f"COVERAGE: records {first}-{last} of {report['total']} (newest first) re-checked"]
    if report.get("unchecked_newer"):
        parts.append(f"{report['unchecked_newer']} NEWER record(s) NOT CHECKED")
    if report.get("unchecked_older"):
        parts.append(f"{report['unchecked_older']} OLDER record(s) NOT CHECKED")
    if not report.get("unchecked_newer") and not report.get("unchecked_older") and not report["cancelled"]:
        parts.append("every record of the well was re-checked")
    if report["cancelled"]:
        parts.append("CANCELLED before the end")
    if report.get("changed_during_sweep"):
        parts.append("CHANGED_DURING_SWEEP: the number of records changed while the sweep ran; coverage is not "
                     "guaranteed - run it again")
    return "; ".join(parts) + "."


def export_csv(report: Dict[str, Any], path: str, *, well_label: str = "") -> int:
    """M678: write the report for manual review (coverage first, then per-source totals, then every row)."""
    import csv

    with open(path, "w", newline="", encoding="utf-8") as handle:
        out = csv.writer(handle)
        out.writerow(["Integrity sweep", report["version"]])
        out.writerow(["Well", well_label or report["well_id"]])
        out.writerow(["At (UTC)", report["at"]])
        out.writerow(["Rows SHA-256", report["rows_sha256"]])
        out.writerow(["Coverage", coverage_statement(report)])
        out.writerow(["Summary", summary_line(report)])
        out.writerow(["Note", "Read-only re-check: nothing was stored, repaired or approved."])
        out.writerow([])
        out.writerow(["Source", "Records of the well", "Re-checked"])
        for row in report.get("coverage", []):
            out.writerow([row["source"], row["total"], row["checked"]])
        out.writerow([])
        out.writerow(["Source", "Id", "Name", "Method", "Version", "Status", "Detail"])
        for r in report["rows"]:
            out.writerow([r["source"], r["record_id"], r["name"] or "", r["method"] or "", r["version"] or "",
                          r["status"], r["detail"]])
    return len(report["rows"])


def export_html(report: Dict[str, Any], path: str, *, well_label: str = "") -> int:
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("<html><body>" + render_html(report, well_label=well_label) + "</body></html>")
    return len(report["rows"])


def summary_line(report: Dict[str, Any]) -> str:
    counts = ", ".join(f"{k} {v}" for k, v in sorted(report["counts"].items())) or "no records"
    tail = []
    if report["truncated"]:
        tail.append(f"TRUNCATED: {report['checked']} of {report['total']} records checked")
    if report["cancelled"]:
        tail.append("CANCELLED before the end")
    if report["isolation_breaches"]:
        tail.append(f"{report['isolation_breaches']} record(s) of another well were refused")
    return (f"{SWEEP_VERSION}: {report['checked']} record(s) re-checked, nothing written - {counts}; "
            f"{report['attention']} need attention" + ("; " + "; ".join(tail) if tail else "") + ".")


def render_html(report: Dict[str, Any], *, well_label: str = "") -> str:
    esc = html.escape
    head = (f"<h3>Integrity sweep - {esc(well_label or str(report['well_id']))}</h3>"
            f"<p>{esc(summary_line(report))}</p><p><b>{esc(coverage_statement(report))}</b></p>"
            f"<p>rows SHA-256 {esc(report['rows_sha256'])}; {esc(report['at'])}</p>")
    body = "".join(
        f"<tr><td>{esc(r['source'])}</td><td>{r['record_id']}</td><td>{esc(r['name'] or '')}</td>"
        f"<td>{esc(r['method'] or '')}</td><td>{esc(r['version'] or '')}</td><td><b>{esc(r['status'])}</b></td>"
        f"<td>{esc(r['detail'])}</td></tr>" for r in report["rows"])
    return (head + "<table border='1' cellspacing='0' cellpadding='3'><tr><th>Source</th><th>Id</th><th>Name</th>"
            "<th>Method</th><th>Version</th><th>Status</th><th>Detail</th></tr>" + body + "</table>")
