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


def sweep(db, well_id: int, *, limit: int = DEFAULT_LIMIT, sources=None,
          progress: Optional[Callable[[int, int], bool]] = None) -> Dict[str, Any]:
    """Re-check the well's records; ``progress(done, total)`` may return False to stop (reported as CANCELLED)."""
    from core import calculation_history as ch

    if not well_id:
        raise ValueError("select a well first")
    total = ch.count_history(db, well_id=int(well_id), sources=sources)
    entries = ch.load_history(db, well_id=int(well_id), sources=sources, limit=int(limit))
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
    return {"version": SWEEP_VERSION, "well_id": int(well_id), "checked": len(rows), "total": total,
            "truncated": total > len(entries), "cancelled": cancelled, "counts": counts, "rows": rows,
            "attention": len(attention), "isolation_breaches": counts.get(ISOLATION_BREACH, 0),
            "rows_sha256": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}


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
            f"<p>{esc(summary_line(report))}</p><p>rows SHA-256 {esc(report['rows_sha256'])}; {esc(report['at'])}</p>")
    body = "".join(
        f"<tr><td>{esc(r['source'])}</td><td>{r['record_id']}</td><td>{esc(r['name'] or '')}</td>"
        f"<td>{esc(r['method'] or '')}</td><td>{esc(r['version'] or '')}</td><td><b>{esc(r['status'])}</b></td>"
        f"<td>{esc(r['detail'])}</td></tr>" for r in report["rows"])
    return (head + "<table border='1' cellspacing='0' cellpadding='3'><tr><th>Source</th><th>Id</th><th>Name</th>"
            "<th>Method</th><th>Version</th><th>Status</th><th>Detail</th></tr>" + body + "</table>")
