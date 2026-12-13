"""EOWR sections: stored operational records plus PF R-18 engineering/workspace summaries.

The six source-data record sets (bit records, BHA, time logs, material requests and equipment logs) are rendered
from collected ORM rows. PF R-18 adds a read-only, report-time Well Workspace status and stored P9 vertical-well
stability cases. HTML/PDF, Excel, CSV, JSON and the end-of-well package share the same report snapshot and
manifest. Stability values and profiles are read from immutable saved cases only: no calculation is run and no
historical record is altered.

Rules (no fabrication, nothing silent):

* **Source data only.** Every rendered row is a stored record of the selected well; every row names its source
  (table, primary key and, where recorded, the daily report it belongs to). Nothing is derived, summed, deduplicated
  or converted: values are reproduced as stored, with the unit of the column they were entered in.
* **Chronology.** Rows are ordered by their own date (daily-report date for time logs and BHA, report date for bit
  records, request date, service date), then by time of day, then by primary key. Undated rows sort last.
* **States.** A section is ``INCLUDED`` with its row count, ``NOT_RECORDED`` when the scope has no row (stored
  records with an empty payload are counted and named, never shown as zero), ``QUERY_FAILED`` when the table could
  not be read (never shown as "none recorded"), and ``NOT_RENDERED`` when a stored payload exists but cannot be read
  as records (malformed JSON) — the unreadable source IDs are named.
* **Period.** With a period (``parse_period``) only records dated inside it are reported; records without a date
  cannot be placed in a period, so they are excluded and counted, never silently included or dropped.
* **Unknown fields.** A bit/BHA payload key that is not a known column is shown in an "Other fields" column, so a
  stored value never disappears from the report.

SYNTHETIC tests only; no field data is embedded here.
"""
from __future__ import annotations

import html as _html
import json
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

SECTIONS_VERSION = "M464 EOWR source-data sections v1"

AVAILABLE, QUERY_FAILED_STATUS = "available", "query-failed"

# (data key, manifest/report title, Excel sheet name)
SECTION_SPECS: Tuple[Tuple[str, str, str], ...] = (
    ("bit_reports", "12. Bit records", "BitRecords"),
    ("bha_reports", "13. BHA components", "BHAComponents"),
    ("time_logs_24h", "14. 24-hour time logs", "TimeLog24H"),
    ("time_logs_morning", "15. Morning tour time logs", "TimeLogMorning"),
    ("requests", "16. Material requests", "MaterialRequests"),
    ("equipment_logs", "17. Equipment logs", "EquipmentLogs"),
)
SECTION_KEYS = tuple(key for key, _title, _sheet in SECTION_SPECS)

# Columns of the W3c bit table (tabs/w3c_section_data.py) with the payload keys that mean the same field. Keys are
# compared after ``_norm`` (lower case, "_" -> " ", single spaces).
BIT_COLUMNS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("Bit No", ("bit no", "bit number", "bit #", "bit")),
    ("Size (in)", ("size (in)", "size", "bit size")),
    ("Manufacturer", ("manufacture", "manufacturer")),
    ("Type", ("type", "bit type")),
    ("IADC", ("iadc code", "iadc")),
    ("Serial No", ("serial no", "serial number", "serial")),
    ("Depth In (m)", ("depth in (m)", "depth in")),
    ("Depth Out (m)", ("depth out (m)", "depth out")),
    ("Metres Drilled", ("metres drilled", "meters drilled", "bit drilled")),
    ("Hours", ("hours", "bit hours")),
    ("ROP (m/hr)", ("rop (m/hr)", "rop", "avg rop")),
    ("Dull Grade", ("dull grade",)),
    ("Reason Pulled", ("reason pulled",)),
)
# Columns of the W4 BHA table (tabs/w4_Downhole_Widget.py).
BHA_COLUMNS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("Component Name", ("component name", "component")),
    ("Tool Type", ("tool type",)),
    ("OD (in)", ("od (in)", "od")),
    ("ID (in)", ("id (in)", "id")),
    ("Length (m)", ("length (m)", "length")),
    ("Serial No", ("serial no", "serial number", "serial")),
    ("Connection Type", ("connection type", "connection")),
    ("Remarks", ("remarks",)),
)
# Fields of the W3c/W4 tables that the EOWR deliberately leaves to the workbook are still reproduced, in "Other".
TIME_LOG_COLUMNS = ("Date", "DDR #", "From", "To", "Duration (h)", "Phase", "Main code", "Sub code", "Status", "NPT",
                    "NPT category", "Activity", "Contractor", "Source")
REQUEST_COLUMNS = ("Request date", "Requested items", "Requested qty", "Unit (requested)", "Outstanding items",
                   "Outstanding qty", "Received items", "Received qty", "Received date", "Backload items",
                   "Backload qty", "Backload date", "Status", "Remarks", "Source")
EQUIPMENT_COLUMNS = ("Service date", "Type", "Name", "Equipment ID", "Manufacturer", "Serial No", "Service type",
                     "Service provider", "Hours worked (h)", "Status", "Notes", "Source")
WORKSPACE_KEY = "well_workspace"
STABILITY_KEY = "wellbore_stability_cases"
STABILITY_PROFILE_KEY = "stability_profile_points"
STABILITY_INPUT_KEY = "stability_profile_inputs"

WORKSPACE_COLUMNS = ("Area", "State", "Summary")
STABILITY_COLUMNS = ("Case ID", "Name", "Created at (UTC)", "Wellbore", "Case type", "Method ID",
                     "Method version", "Scope", "Status", "Summary", "Inputs (JSON or profile sheet)",
                     "Stored outputs (JSON or profile sheet)", "Stored warnings", "Note")
STABILITY_PROFILE_COLUMNS = ("Case ID", "Case name", "Point row", "TVD (m)", "Pore pressure (SG)",
                             "Shear collapse (SG)", "Tensile initiation (SG)", "Shmin (SG)",
                             "Window lower (SG)", "Window upper (SG)", "Window open", "Planned mud weight (SG)",
                             "Planned MW check")
STABILITY_INPUT_COLUMNS = ("Case ID", "Case name", "Input row", "TVD (m)", "Sv (MPa)", "SHmax (MPa)",
                           "Shmin (MPa)", "Pp (MPa)", "UCS (MPa)", "Friction angle (deg)",
                           "Tensile strength (MPa)", "Poisson ratio (-)", "Planned MW (SG)", "Row status",
                           "Status detail")

COLUMNS: Dict[str, Tuple[str, ...]] = {
    "bit_reports": ("Report date",) + tuple(c for c, _a in BIT_COLUMNS) + ("Other fields", "Source"),
    "bha_reports": ("DDR date", "BHA", "#") + tuple(c for c, _a in BHA_COLUMNS) + ("Other fields", "Source"),
    "time_logs_24h": TIME_LOG_COLUMNS,
    "time_logs_morning": TIME_LOG_COLUMNS,
    "requests": REQUEST_COLUMNS,
    "equipment_logs": EQUIPMENT_COLUMNS,
    WORKSPACE_KEY: WORKSPACE_COLUMNS,
    STABILITY_KEY: STABILITY_COLUMNS,
    STABILITY_PROFILE_KEY: STABILITY_PROFILE_COLUMNS,
    STABILITY_INPUT_KEY: STABILITY_INPUT_COLUMNS,
}
NOTES: Dict[str, str] = {
    "bit_reports": ("Each stored bit report is a snapshot of the bit table; a bit listed in several snapshots appears "
                    "once per snapshot (no identity rule is assumed, nothing is deduplicated). Values are reproduced "
                    "as stored in the W3c bit table units."),
    "bha_reports": ("Components are listed in their stored order; no string length or weight is derived. Legacy "
                    "named BHA configurations are listed under their configuration name."),
    "time_logs_24h": "Ordered by daily-report date and start time. Durations are the stored values (hours).",
    "time_logs_morning": "Ordered by daily-report date and start time. Durations are the stored values (hours).",
    "requests": ("Quantities are reproduced as stored. Only the requested quantity carries a unit field; outstanding, "
                 "received and backload quantities are stored without their own unit."),
    "equipment_logs": "Ordered by service date; equipment without a service date is listed last.",
    WORKSPACE_KEY: ("Read-only, whole-well workspace snapshot at report generation; statuses and summaries are not "
                    "narrowed by an EOWR date period."),
    STABILITY_KEY: ("Immutable wellbore-stability cases stored for this well; SCREENING only. Stored inputs and "
                    "outputs are reported as saved and are not recalculated. Profile points are plotted without "
                    "interpolation."),
    STABILITY_PROFILE_KEY: "Stored per-depth results from saved stability profiles; no points are interpolated.",
    STABILITY_INPUT_KEY: ("Frozen profile inputs and stored per-row statuses copied from each saved stability case, "
                          "including missing/invalid rows; no input is repaired or re-evaluated."),
}


@dataclass
class SectionResult:
    key: str
    title: str
    status: str                       # INCLUDED / NOT_RECORDED / QUERY_FAILED / NOT_RENDERED (report_sections)
    rows: List[Dict[str, str]] = field(default_factory=list)
    sources: int = 0                  # stored records read for the scope (after the period filter)
    empty_sources: List[str] = field(default_factory=list)
    unreadable: List[str] = field(default_factory=list)
    excluded_undated: int = 0
    detail: str = ""


# ------------------------------------------------------------------------------------------------------- helpers
def _norm(key: Any) -> str:
    return " ".join(str(key).replace("_", " ").lower().split())


def _text(value: Any) -> str:
    """Stored value as display text; an absent value is "—" (never 0, never blank)."""
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if hasattr(value, "strftime"):                      # datetime.time
        return value.strftime("%H:%M")
    text = str(value).strip()
    return text if text else "—"


def _date_of(value: Any) -> Optional[date]:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return None


def parse_period(period: Any) -> Optional[Tuple[date, date]]:
    """``None`` (whole well) or an inclusive (from, to) pair of dates / ISO strings. Anything else is refused."""
    if period is None:
        return None
    if not isinstance(period, (tuple, list)) or len(period) != 2:
        raise ValueError("EOWR period must be a (from, to) pair")
    out = []
    for value in period:
        if isinstance(value, str):
            value = date.fromisoformat(value.strip())
        value = _date_of(value)
        if value is None:
            raise ValueError("EOWR period bounds must be dates")
        out.append(value)
    if out[0] > out[1]:
        raise ValueError(f"EOWR period starts after it ends ({out[0]} > {out[1]})")
    return out[0], out[1]


def period_label(period: Optional[Tuple[date, date]]) -> str:
    if period is None:
        return "Whole-Well Aggregate"
    return (f"Period {period[0].isoformat()} to {period[1].isoformat()} (dated records only; sections, surveys, "
            f"personnel, services and transport are undated and stay whole-well; the workspace is a current "
            f"whole-well snapshot)")


def within(value: Any, period: Optional[Tuple[date, date]]) -> bool:
    if period is None:
        return True
    d = _date_of(value)
    return d is not None and period[0] <= d <= period[1]


def filter_period(rows: Optional[Sequence[Any]], period, date_of: Callable[[Any], Any]):
    """(kept rows, number of undated rows excluded). ``None`` (query failed) stays ``None``."""
    if rows is None or period is None:
        return rows, 0
    kept = [r for r in rows if within(date_of(r), period)]
    undated = sum(1 for r in rows if _date_of(date_of(r)) is None)
    return kept, undated


def _payload_records(value: Any) -> Tuple[Optional[List[Tuple[str, Dict[str, Any]]]], str]:
    """Stored JSON payload -> [(configuration name, record)], or (None, reason) when it is not readable as records."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return [], ""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError as exc:
            return None, f"malformed JSON ({exc.msg})"
    if value is None:
        return [], ""
    if isinstance(value, list):
        if not all(isinstance(r, dict) for r in value):
            return None, "not a list of records"
        return [("", r) for r in value], ""
    if isinstance(value, dict):                          # legacy named configurations {name: [records]}
        out: List[Tuple[str, Dict[str, Any]]] = []
        for name, rows in value.items():
            if isinstance(rows, str):
                try:
                    rows = json.loads(rows)
                except ValueError as exc:
                    return None, f"configuration {name!r}: malformed JSON ({exc.msg})"
            if rows is None:
                continue
            if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
                return None, f"configuration {name!r} is not a list of records"
            out.extend((str(name), r) for r in rows)
        return out, ""
    return None, f"unexpected payload type {type(value).__name__}"


def _map_columns(record: Dict[str, Any], columns) -> Dict[str, str]:
    by_norm = {}
    for key, value in record.items():
        by_norm.setdefault(_norm(key), (key, value))
    used = set()
    out: Dict[str, str] = {}
    for column, aliases in columns:
        hit = next((a for a in (_norm(column),) + aliases if a in by_norm), None)
        if hit is None:
            out[column] = "—"
        else:
            used.add(hit)
            out[column] = _text(by_norm[hit][1])
    other = [f"{key}={_text(value)}" for norm, (key, value) in by_norm.items()
             if norm not in used and value not in (None, "")]
    out["Other fields"] = "; ".join(other) if other else "—"
    return out


def _sort_key(d: Any, *rest: Any) -> Tuple:
    d = _date_of(d)
    return (d is None, d or date.min) + tuple((x is None, x if x is not None else 0) for x in rest)


def _report_index(daily_reports: Iterable[Any]) -> Dict[Any, Tuple[Optional[date], Any]]:
    return {getattr(r, "id", None): (_date_of(getattr(r, "report_date", None)), getattr(r, "report_number", None))
            for r in daily_reports or ()}


def _ddr_ref(report_id: Any, index) -> str:
    if report_id is None:
        return "no daily report"
    d, number = index.get(report_id, (None, None))
    return f"DDR id {report_id}" + (f" #{number}" if number not in (None, "") else "") + (f" {d}" if d else "")


# ---------------------------------------------------------------------------------------------- section builders
def _bit_rows(records, index):
    rows, empty, unreadable, sources = [], [], [], 0
    for rep in sorted(records, key=lambda r: _sort_key(r.report_date, r.id)):
        sources += 1
        src = f"bit_reports id {rep.id} ({_ddr_ref(rep.report_id, index)})"
        payload, reason = _payload_records(rep.bit_records_json)
        if payload is None:
            unreadable.append(f"{src}: {reason}")
            continue
        if not payload:
            empty.append(src)
            continue
        for n, (_cfg, rec) in enumerate(payload, 1):
            row = {"Report date": _text(rep.report_date)}
            row.update(_map_columns(rec, BIT_COLUMNS))
            row["Source"] = f"{src}, record {n}"
            rows.append(row)
    return rows, sources, empty, unreadable


def _bha_rows(records, index):
    rows, empty, unreadable, sources = [], [], [], 0

    def key(r):
        return _sort_key(index.get(r.report_id, (None, None))[0], r.id)

    for rep in sorted(records, key=key):
        sources += 1
        src = f"bha_reports id {rep.id} ({_ddr_ref(rep.report_id, index)})"
        payload, reason = _payload_records(rep.bha_data_json)
        if payload is None:
            unreadable.append(f"{src}: {reason}")
            continue
        if not payload:
            empty.append(src)
            continue
        for n, (cfg, rec) in enumerate(payload, 1):
            row = {"DDR date": _text(index.get(rep.report_id, (None, None))[0]),
                   "BHA": _text(rep.bha_name) + (f" / {cfg} (legacy configuration)" if cfg else ""), "#": str(n)}
            row.update(_map_columns(rec, BHA_COLUMNS))
            row["Source"] = f"{src}, component {n}"
            rows.append(row)
    return rows, sources, empty, unreadable


def _time_rows(records, index, table):
    rows = []

    def key(r):
        return _sort_key(index.get(r.report_id, (None, None))[0], r.time_from, r.id)

    for log in sorted(records, key=key):
        d, number = index.get(log.report_id, (None, None))
        rows.append({
            "Date": _text(d), "DDR #": _text(number), "From": _text(log.time_from), "To": _text(log.time_to),
            "Duration (h)": _text(log.duration), "Phase": _text(log.main_phase), "Main code": _text(log.main_code),
            "Sub code": _text(log.sub_code), "Status": _text(log.status),
            "NPT": "Yes" if log.is_npt else ("No" if log.is_npt is not None else "—"),
            "NPT category": _text(log.npt_category), "Activity": _text(log.activity_description),
            "Contractor": _text(log.contractor), "Source": f"{table} id {log.id} ({_ddr_ref(log.report_id, index)})",
        })
    return rows, len(records), [], []


def _request_rows(records, index):
    rows = []
    for r in sorted(records, key=lambda r: _sort_key(r.request_date, r.id)):
        rows.append({
            "Request date": _text(r.request_date), "Requested items": _text(r.requested_items),
            "Requested qty": _text(r.requested_quantity), "Unit (requested)": _text(r.requested_unit),
            "Outstanding items": _text(r.outstanding_items), "Outstanding qty": _text(r.outstanding_quantity),
            "Received items": _text(r.received_items), "Received qty": _text(r.received_quantity),
            "Received date": _text(r.received_date), "Backload items": _text(r.backload_items),
            "Backload qty": _text(r.backload_quantity), "Backload date": _text(r.backload_date),
            "Status": _text(r.status), "Remarks": _text(r.remarks),
            "Source": f"material_requests id {r.id} ({_ddr_ref(r.report_id, index)})",
        })
    return rows, len(records), [], []


def _equipment_rows(records, index):
    rows = []
    for e in sorted(records, key=lambda e: _sort_key(e.service_date, e.id)):
        rows.append({
            "Service date": _text(e.service_date), "Type": _text(e.equipment_type), "Name": _text(e.equipment_name),
            "Equipment ID": _text(e.equipment_id), "Manufacturer": _text(e.manufacturer),
            "Serial No": _text(e.serial_number), "Service type": _text(e.service_type),
            "Service provider": _text(e.service_provider), "Hours worked (h)": _text(e.hours_worked),
            "Status": _text(e.status), "Notes": _text(e.notes),
            "Source": f"equipment_logs id {e.id} ({_ddr_ref(e.report_id, index)})",
        })
    return rows, len(records), [], []


_BUILDERS = {
    "bit_reports": _bit_rows,
    "bha_reports": _bha_rows,
    "time_logs_24h": lambda recs, idx: _time_rows(recs, idx, "time_logs_24h"),
    "time_logs_morning": lambda recs, idx: _time_rows(recs, idx, "time_logs_morning"),
    "requests": _request_rows,
    "equipment_logs": _equipment_rows,
}


def analyse(data: Dict[str, Any]) -> List[SectionResult]:
    """The six source-data sections of an EOWR from its collected data (pure; the same for every format)."""
    from core.report_sections import INCLUDED, NOT_RECORDED, NOT_RENDERED, QUERY_FAILED

    index = _report_index(data.get("daily_reports") or ())
    status = data.get("source_query_status") or {}
    excluded = data.get("period_excluded_undated") or {}
    out = []
    for key, title, _sheet in SECTION_SPECS:
        records = data.get(key)
        undated = int(excluded.get(key) or 0)
        undated_text = (f"; {undated} undated record(s) excluded from the period" if undated else "")
        if records is None or status.get(key) == QUERY_FAILED_STATUS:
            out.append(SectionResult(key, title, QUERY_FAILED, excluded_undated=undated,
                                     detail=f"{key} query failed; this section is not assessed (not 'none recorded')"))
            continue
        rows, sources, empty, unreadable = _BUILDERS[key](list(records), index)
        if unreadable:
            state = NOT_RENDERED
            detail = (f"{len(unreadable)} of {sources} stored record(s) unreadable and not rendered: "
                      f"{'; '.join(unreadable)}; {len(rows)} row(s) rendered from the others")
        elif rows:
            state, detail = INCLUDED, f"{len(rows)} row(s) from {sources} stored record(s)"
        else:
            state = NOT_RECORDED
            detail = (f"{len(empty)} stored record(s) with no rows ({'; '.join(empty)}); not a reported zero"
                      if empty else "none recorded for this scope; not a reported zero")
        out.append(SectionResult(key, title, state, rows, sources, empty, unreadable, undated, detail + undated_text))
    return out


# -------------------------------------------------------------------------------------------- R-18 integration
WORKSPACE_TITLE = "18. Well workspace summary"
STABILITY_TITLE = "19. Stored wellbore-stability cases"


def _result_value(values: Any, key: str) -> Any:
    if not isinstance(values, dict):
        return None
    entry = values.get(key)
    return entry.get("value") if isinstance(entry, dict) and "value" in entry else entry


def _profile_case(case: Dict[str, Any]) -> bool:
    inputs = case.get("inputs")
    return isinstance(inputs, dict) and isinstance(inputs.get("profile_rows"), dict)


def _profile_points(case: Dict[str, Any]) -> Optional[List[Dict[str, Any]]]:
    points = _result_value(case.get("results"), "points")
    return points if isinstance(points, list) and all(isinstance(point, dict) for point in points) else None


def _profile_inputs(case: Dict[str, Any]) -> Optional[List[Dict[str, Any]]]:
    inputs = case.get("inputs")
    entry = inputs.get("profile_rows") if isinstance(inputs, dict) else None
    rows = entry.get("value") if isinstance(entry, dict) else None
    return rows if isinstance(rows, list) and all(isinstance(row, dict) for row in rows) else None


def _profile_row_statuses(case: Dict[str, Any]) -> Optional[List[Dict[str, Any]]]:
    statuses = _result_value(case.get("results"), "row_status")
    return statuses if isinstance(statuses, list) and all(isinstance(row, dict) for row in statuses) else None


def _compact_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def _display(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (dict, list, tuple)):
        return _compact_json(value)
    return _text(value)


def _case_summary(case: Dict[str, Any]) -> Tuple[str, str, bool]:
    """(case kind, stored-result summary, payload readable) — no evaluation or interpolation."""
    inputs, results = case.get("inputs"), case.get("results")
    if not isinstance(inputs, dict) or not isinstance(results, dict):
        return "Unknown", "Stored input or result payload is unreadable.", False
    if _profile_case(case):
        points, rows = _profile_points(case), _profile_inputs(case)
        if points is None or rows is None:
            return "Depth profile", "Stored profile inputs or points are unreadable.", False
        narrowest = _result_value(results, "narrowest")
        summary = f"{len(points)} stored depth point(s); {len(rows)} frozen input row(s)"
        if isinstance(narrowest, dict):
            summary += (f"; narrowest at TVD {_display(narrowest.get('tvd_m'))} m, "
                        f"{_display(narrowest.get('lower_sg'))}–{_display(narrowest.get('upper_sg'))} SG")
        elif not points:
            summary += "; no plotted points"
        return "Depth profile", summary, True
    if not results:
        return "Single depth", "No stored result fields; window state unknown; not a reported zero.", False
    lower, upper = _result_value(results, "window_lower_sg"), _result_value(results, "window_upper_sg")
    is_open = _result_value(results, "window_open")
    window_state = "open" if is_open is True else "closed" if is_open is False else "unknown"
    if lower is None or upper is None:
        summary = f"Stored window bounds are not available; stored window state is {window_state}."
    else:
        summary = f"Stored window {window_state}: {_display(lower)}–{_display(upper)} SG"
    planned = _result_value(results, "mud_weight_sg")
    check = _result_value(results, "mud_weight_check")
    if planned is not None:
        summary += f"; planned MW {_display(planned)} SG ({_display(check)})"
    return "Single depth", summary, True


def workspace_section(data: Dict[str, Any]) -> SectionResult:
    from core.report_sections import INCLUDED, NOT_RECORDED, QUERY_FAILED

    if data.get("well_workspace_query_status") == "query-failed":
        return SectionResult(WORKSPACE_KEY, WORKSPACE_TITLE, QUERY_FAILED,
                             detail="well-workspace summary query failed; status is not assessed")
    areas = data.get("well_workspace_areas")
    if not isinstance(areas, list):
        areas = []
    rows = [{"Area": str(area.get("title") or area.get("key") or "Unknown area"),
             "State": str(area.get("state") or "UNKNOWN"),
             "Summary": str(area.get("summary") or "—")}
            for area in areas if isinstance(area, dict)]
    if not rows:
        return SectionResult(WORKSPACE_KEY, WORKSPACE_TITLE, NOT_RECORDED,
                             detail="no workspace area summary returned; not a reported zero")
    headline = data.get("well_workspace_headline") or ""
    detail = (f"{len(rows)} read-only area(s); current whole-well snapshot at report generation "
              "(not narrowed by the EOWR date period)" + (f"; {headline}" if headline else ""))
    return SectionResult(WORKSPACE_KEY, WORKSPACE_TITLE, INCLUDED, rows=rows, sources=len(rows), detail=detail)


def stability_section(data: Dict[str, Any]) -> SectionResult:
    from core.report_sections import INCLUDED, NOT_RECORDED, NOT_RENDERED, QUERY_FAILED

    if data.get("wellbore_stability_query_status") == "query-failed":
        return SectionResult(STABILITY_KEY, STABILITY_TITLE, QUERY_FAILED,
                             detail="stored wellbore-stability case query failed; cases are not assessed")
    cases = data.get("wellbore_stability_cases")
    if not isinstance(cases, list):
        cases = []
    rows, unreadable, profile_count, point_count = [], [], 0, 0
    for case in cases:
        if not isinstance(case, dict):
            unreadable.append("calculation_cases: unreadable case row")
            continue
        case_id = case.get("id")
        kind, summary, readable = _case_summary(case)
        if kind == "Depth profile":
            profile_count += 1
            points = _profile_points(case)
            point_count += len(points or [])
        if not readable:
            unreadable.append(f"calculation_cases id {case_id}: stored inputs/results are unreadable")
        input_text = (f"{len(_profile_inputs(case) or [])} frozen input row(s) in Stability Profile Inputs sheet"
                      if kind == "Depth profile" else _compact_json(case.get("inputs")))
        result_text = (f"{len(_profile_points(case) or [])} stored point(s) in Stability Depth Profile sheet"
                       if kind == "Depth profile" else _compact_json(case.get("results")))
        rows.append({
            "Case ID": _display(case_id), "Name": _display(case.get("name")),
            "Created at (UTC)": _display(case.get("created_at")), "Wellbore": _display(case.get("wellbore")),
            "Case type": kind, "Method ID": _display(case.get("method")),
            "Method version": _display(case.get("method_version")), "Scope": _display(case.get("scope")),
            "Status": "STORED" if readable else NOT_RENDERED, "Summary": summary,
            "Inputs (JSON or profile sheet)": input_text,
            "Stored outputs (JSON or profile sheet)": result_text,
            "Stored warnings": _display(_result_value(case.get("results"), "warnings")),
            "Note": _display(case.get("note")),
        })
    if unreadable:
        state = NOT_RENDERED
    elif rows:
        state = INCLUDED
    else:
        state = NOT_RECORDED
    if not cases:
        detail = "no stored wellbore-stability case for this scope; not a reported zero"
    else:
        detail = (f"{len(cases)} stored case(s); {profile_count} depth profile(s), {point_count} stored point(s); "
                  "immutable historical outputs only — not recalculated or interpolated")
        if unreadable:
            detail += "; unreadable: " + "; ".join(unreadable)
    return SectionResult(STABILITY_KEY, STABILITY_TITLE, state, rows=rows, sources=len(cases),
                         unreadable=unreadable, detail=detail)


def integrated_results(data: Dict[str, Any]) -> List[SectionResult]:
    """The PF R-18 workspace and stored-stability sections, shared by every EOWR output format."""
    return [workspace_section(data), stability_section(data)]


def stability_profile_records(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Stored depth-window points for Excel/CSV/JSON plots; inputs are never re-evaluated."""
    records = []
    for case in data.get("wellbore_stability_cases") or []:
        if not isinstance(case, dict) or not _profile_case(case):
            continue
        for index, point in enumerate(_profile_points(case) or [], 1):
            records.append({
                "Case ID": case.get("id"), "Case name": case.get("name"),
                "Point row": point.get("row", index), "TVD (m)": point.get("tvd_m"),
                "Pore pressure (SG)": point.get("pore_pressure_sg"),
                "Shear collapse (SG)": point.get("collapse_sg"),
                "Tensile initiation (SG)": point.get("tensile_initiation_sg"),
                "Shmin (SG)": point.get("shmin_sg"),
                "Window lower (SG)": point.get("window_lower_sg"),
                "Window upper (SG)": point.get("window_upper_sg"),
                "Window open": point.get("window_open"),
                "Planned mud weight (SG)": point.get("mud_weight_sg"),
                "Planned MW check": point.get("mud_weight_check"),
            })
    return records


def stability_profile_input_records(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Frozen inputs and stored per-row validation states, including rows the calculation did not plot."""
    records = []
    for case in data.get("wellbore_stability_cases") or []:
        if not isinstance(case, dict) or not _profile_case(case):
            continue
        statuses = _profile_row_statuses(case) or []
        status_by_row = {status.get("row"): status for status in statuses if status.get("row") is not None}
        for index, row in enumerate(_profile_inputs(case) or [], 1):
            status = status_by_row.get(index) or {}
            records.append({
                "Case ID": case.get("id"), "Case name": case.get("name"), "Input row": index,
                "TVD (m)": row.get("tvd_m"), "Sv (MPa)": row.get("sv_mpa"),
                "SHmax (MPa)": row.get("shmax_mpa"), "Shmin (MPa)": row.get("shmin_mpa"),
                "Pp (MPa)": row.get("pp_mpa"), "UCS (MPa)": row.get("ucs_mpa"),
                "Friction angle (deg)": row.get("friction_angle_deg"),
                "Tensile strength (MPa)": row.get("tensile_mpa"), "Poisson ratio (-)": row.get("poisson"),
                "Planned MW (SG)": row.get("mud_weight_sg"), "Row status": status.get("status"),
                "Status detail": status.get("message"),
            })
    return records


def stability_profile_sheet_status(data: Dict[str, Any], records: List[Dict[str, Any]],
                                   *, inputs: bool = False) -> Tuple[str, str]:
    """Status for a profile sheet with no rows or incomplete stored cases; never infer a successful empty query."""
    from core.report_sections import INCLUDED, NOT_RECORDED, NOT_RENDERED, QUERY_FAILED

    if data.get("wellbore_stability_query_status") == "query-failed":
        return QUERY_FAILED, "stored stability-case query failed; profile data is not assessed"
    section = stability_section(data)
    if section.status == NOT_RENDERED:
        return NOT_RENDERED, "one or more stored stability cases are unreadable; see the case status above"
    if records:
        return INCLUDED, f"{len(records)} stored profile {'input row(s)' if inputs else 'point(s)'}"
    profiles = [case for case in data.get("wellbore_stability_cases") or []
                if isinstance(case, dict) and _profile_case(case)]
    if not profiles:
        return NOT_RECORDED, "no saved depth-profile case in this scope; not a reported zero"
    return NOT_RECORDED, (f"saved depth-profile case(s) contain no stored {'input rows' if inputs else 'points'}; "
                          "not a reported zero")


def _plot_png(points: List[Dict[str, Any]], title: str) -> bytes:
    """A static display of the stored profile points only (no fill between depths, no interpolation)."""
    import io
    import math
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    figure = Figure(figsize=(7.4, 4.7), dpi=110)
    canvas = FigureCanvasAgg(figure)
    axis = figure.add_subplot(1, 1, 1)
    def numeric(value):
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))

    depths = [point.get("tvd_m") if numeric(point.get("tvd_m")) else math.nan for point in points]

    def series(key):
        return [point.get(key) if numeric(point.get(key)) else math.nan for point in points]

    axis.plot(series("pore_pressure_sg"), depths, "o", linestyle="None", label="pore pressure")
    axis.plot(series("collapse_sg"), depths, "s", linestyle="None", label="shear collapse")
    axis.plot(series("tensile_initiation_sg"), depths, "^", linestyle="None", label="tensile initiation")
    axis.plot(series("shmin_sg"), depths, "v", linestyle="None", label="Shmin")
    open_points = [point for point in points if point.get("window_open") is True and
                   numeric(point.get("tvd_m")) and numeric(point.get("window_lower_sg")) and
                   numeric(point.get("window_upper_sg"))]
    if open_points:
        axis.hlines([point["tvd_m"] for point in open_points],
                    [point["window_lower_sg"] for point in open_points],
                    [point["window_upper_sg"] for point in open_points], color="#5cb85c", alpha=0.7,
                    linewidth=4, label="window at evaluated depths only")
    if any(numeric(point.get("mud_weight_sg")) for point in points):
        axis.plot(series("mud_weight_sg"), depths, "kD", linestyle="None", label="planned MW")
    axis.invert_yaxis()
    axis.set_xlabel("Equivalent mud weight (SG)")
    axis.set_ylabel("True vertical depth (m)")
    axis.set_title(title)
    axis.grid(True, alpha=0.2)
    axis.legend(fontsize=7)
    figure.tight_layout()
    output = io.BytesIO()
    canvas.print_png(output)
    return output.getvalue()


def _table_html(headers: Sequence[str], rows: Sequence[Dict[str, Any]]) -> str:
    e = _html.escape
    out = ['<table class="table"><tr>' + "".join(f"<th>{e(h)}</th>" for h in headers) + "</tr>"]
    for row in rows:
        out.append("<tr>" + "".join(f"<td>{e(_display(row.get(h)))}</td>" for h in headers) + "</tr>")
    return "".join(out) + "</table>"


def _pairs_html(values: Dict[str, Any], *, unwrap: bool = False) -> str:
    rows = []
    for key, raw in values.items():
        value = _result_value(values, key) if unwrap else raw
        rows.append({"Field": key, "Value": _display(value)})
    return _table_html(("Field", "Value"), rows)


def html_integrated_sections(data: Dict[str, Any]) -> str:
    """Escaped HTML for the R-18 sections; profile plots are embedded for HTML and Qt PDF output."""
    from core.report_sections import NOT_RECORDED, QUERY_FAILED

    e = _html.escape
    workspace, stability = integrated_results(data)
    parts = [f"<h1>{e(workspace.title)}</h1>", f"<p class=\"note\">{e(NOTES[WORKSPACE_KEY])}</p>"]
    if workspace.status == QUERY_FAILED:
        parts.append(f"<p class=\"note\">{e(workspace.detail)}.</p>")
    elif workspace.status == NOT_RECORDED:
        parts.append(f"<p class=\"note\">Not recorded: {e(workspace.detail)}.</p>")
    else:
        headline = data.get("well_workspace_headline") or ""
        if headline:
            parts.append(f"<p class=\"note\">{e(str(headline))}</p>")
        parts.append(_table_html(WORKSPACE_COLUMNS, workspace.rows))

    parts.extend((f"<h1>{e(stability.title)}</h1>", f"<p class=\"note\">{e(NOTES[STABILITY_KEY])}</p>"))
    if stability.status == QUERY_FAILED:
        parts.append(f"<p class=\"note\">Data unavailable — {e(stability.detail)}.</p>")
    elif stability.status == NOT_RECORDED:
        parts.append(f"<p class=\"note\">Not recorded: {e(stability.detail)}.</p>")
    else:
        if stability.detail:
            parts.append(f"<p class=\"note\">{e(stability.detail)}.</p>")
        for case in data.get("wellbore_stability_cases") or []:
            if not isinstance(case, dict):
                continue
            case_id = _display(case.get("id"))
            name = _display(case.get("name"))
            kind, summary, readable = _case_summary(case)
            parts.append(f"<h2>Case #{e(case_id)} — {e(name)}</h2>")
            parts.append("<p>" + e(f"{kind}; {summary}; wellbore {_display(case.get('wellbore'))}; "
                                    f"method {_display(case.get('method'))} {_display(case.get('method_version'))}; "
                                    f"scope {_display(case.get('scope'))}; stored only, not recalculated") + "</p>")
            if not readable:
                parts.append("<p class=\"note\">This stored case payload is unreadable; no values or plot are inferred.</p>")
                continue
            if _profile_case(case):
                points, inputs = _profile_points(case) or [], _profile_inputs(case) or []
                if points:
                    try:
                        png = _plot_png(points, f"Saved mud-weight window profile — case #{case_id}")
                        import base64
                        encoded = base64.b64encode(png).decode("ascii")
                        parts.append(f'<img alt="Saved stability profile {e(case_id)}" '
                                     f'style="width:100%;max-width:700px" src="data:image/png;base64,{encoded}">')
                    except (ImportError, ValueError, TypeError, RuntimeError):
                        parts.append("<p class=\"note\">Plot rendering unavailable; the stored numeric points follow.</p>")
                warnings = _result_value(case.get("results"), "warnings")
                if isinstance(warnings, list) and warnings:
                    parts.append("<p class=\"note\">Stored warnings: " + e("; ".join(str(w) for w in warnings)) + "</p>")
                if inputs:
                    parts.append("<h3>Frozen profile inputs and row status (stored values)</h3>")
                    statuses = _profile_row_statuses(case) or []
                    status_by_row = {status.get("row"): status for status in statuses
                                     if status.get("row") is not None}
                    input_rows = []
                    for number, row in enumerate(inputs, 1):
                        status = status_by_row.get(number) or {}
                        input_rows.append({"Input row": number, **row,
                                           "Row status": status.get("status"),
                                           "Status detail": status.get("message")})
                    headers = tuple(dict.fromkeys(key for row in input_rows for key in row))
                    parts.append(_table_html(headers, input_rows))
                if points:
                    parts.append("<h3>Stored depth-profile results (no interpolation)</h3>")
                    parts.append(_table_html(STABILITY_PROFILE_COLUMNS[2:], stability_profile_records(
                        {"wellbore_stability_cases": [case]})))
            else:
                parts.append("<h3>Frozen inputs</h3>")
                parts.append(_pairs_html(case.get("inputs") or {}))
                results = case.get("results") or {}
                parts.append("<h3>Stored results</h3>")
                parts.append(_pairs_html(results, unwrap=True))
                warnings = _result_value(results, "warnings")
                if isinstance(warnings, list) and warnings:
                    parts.append("<p class=\"note\">Warnings: " + e("; ".join(str(w) for w in warnings)) + "</p>")
    return "".join(parts)


# ------------------------------------------------------------------------------------------------------- output
def html_sections(results: Sequence[SectionResult]) -> str:
    """Escaped HTML for the six sections (every stored text is escaped: payloads are user/import data)."""
    from core.report_sections import NOT_RECORDED, QUERY_FAILED

    e = _html.escape
    parts = []
    for res in results:
        parts.append(f"<h1>{e(res.title)}</h1>")
        parts.append(f'<p style="font-size:7pt;color:#666">{e(NOTES[res.key])}</p>')
        if res.status == QUERY_FAILED:
            parts.append(f'<p class="note">Data unavailable — the {e(res.key)} query failed; this section is not '
                         f'assessed and is not a statement that nothing was recorded.</p>')
            continue
        if res.status == NOT_RECORDED:
            parts.append(f'<p class="note">Not recorded: {e(res.detail)}.</p>')
        if res.unreadable:
            parts.append('<p class="note"><b>Unreadable stored records (not rendered):</b> '
                         + e("; ".join(res.unreadable)) + "</p>")
        if res.excluded_undated:
            parts.append(f'<p class="note">{res.excluded_undated} undated record(s) cannot be placed in the period '
                         f'and are excluded.</p>')
        if res.rows:
            cols = COLUMNS[res.key]
            parts.append('<table class="table"><tr>' + "".join(f"<th>{e(c)}</th>" for c in cols) + "</tr>")
            for row in res.rows:
                parts.append("<tr>" + "".join(f"<td>{e(row.get(c, '—'))}</td>" for c in cols) + "</tr>")
            parts.append("</table>")
    return "".join(parts)


def sheet_records(res: SectionResult) -> List[Dict[str, str]]:
    """Rows for the Excel/CSV sheet of a section; a section without rows gets one explicit status row."""
    if res.rows:
        return [{c: row.get(c, "—") for c in COLUMNS[res.key]} for row in res.rows]
    return [{"Status": res.status, "Detail": res.detail}]
