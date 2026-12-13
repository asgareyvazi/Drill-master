"""
Professional Export - Intelligence Platform

Implements spec:
- Export metadata: Company, Project, Field, Well, Section, Report Number, Report Date, Revision, Status, Prepared By, Checked By, Approved By, Generated At UTC, Timezone, Units, Data Quality, Audit ID
- Excel sheets: Executive Summary, Daily Report, Time Logs, Mud, Drilling Parameters, Bit, BHA, Survey, Safety, Logistics, Services, Cost, Data Quality, Validation, Audit, Raw Data
- PDF: Header, Logo, Footer, Page Number, Watermark, Revision, Approval, Tables, Charts, Signature, Data Quality

M110: "Revision" is the latest stored report revision ("No report revision recorded" when there is none;
the template version for a whole-well export) - never a hard-coded "Rev 0". The daily report has no
prepared / checked / approved-by fields, so those names show "not recorded"; the approval workflow record
(``approval_actions``) is shown separately and is a workflow status, not a signature or release approval.
Both formats carry the M93 provenance (scope, sources, revisions, label) in the requested text direction:
the workbook gains a "Provenance" sheet, the PDF a banner and provenance block. The workbook has the 16
core sheets plus "Mud Chemicals" and the report sections (POB ... Downhole Equipment). No PyMuPDF.
"""

from datetime import datetime, timezone, date
import json
from typing import Dict, Any
import logging

logger = logging.getLogger(__name__)

PROFESSIONAL_TEMPLATE_VERSION = "M110 professional export template v1"
NOT_RECORDED_NAME = "not recorded (the daily report has no such field)"
NO_REVISION = "No report revision recorded"
NO_APPROVAL = "No approval recorded in DrillMaster"
APPROVAL_NOTE = "workflow status only — not a signature, not a release approval"
SIGNATURE_STATUS = "UNSIGNED — NOT RELEASE-APPROVED — NOT FIELD-ACCEPTED"


def report_revision_label(db_manager, report_id) -> str:
    """The latest stored revision of a daily report, or the template version for a whole-well export."""
    if report_id is None:
        return f"Whole-well export — {PROFESSIONAL_TEMPLATE_VERSION} (no single report revision)"
    from core.database import ReportRevision
    with db_manager.session_scope() as session:
        row = (session.query(ReportRevision).filter(ReportRevision.report_id == report_id)
               .order_by(ReportRevision.revision_no.desc(), ReportRevision.id.desc()).first())
        if row is None:
            return NO_REVISION
        when = row.created_at.isoformat(sep=" ", timespec="minutes") if row.created_at else "time not recorded"
        return f"Report revision {row.revision_no} ({row.status}, {when})"


def approval_record_label(db_manager, report_id) -> str:
    """The latest approve action of the report workflow, stated as a workflow status (never a signature)."""
    if report_id is None:
        return f"{NO_APPROVAL} (whole-well export)"
    from core.database import ApprovalAction, User
    with db_manager.session_scope() as session:
        row = (session.query(ApprovalAction).filter(ApprovalAction.report_id == report_id,
                                                     ApprovalAction.action == "approve")
               .order_by(ApprovalAction.created_at.desc(), ApprovalAction.id.desc()).first())
        if row is None:
            return NO_APPROVAL
        user = session.get(User, row.user_id) if row.user_id else None
        who = getattr(user, "username", None) or (f"user #{row.user_id}" if row.user_id else "unknown user")
        when = row.created_at.isoformat(sep=" ", timespec="minutes") if row.created_at else "time not recorded"
        return f"Workflow status {row.status} set by {who} on {when} ({APPROVAL_NOTE})"


def _provenance(db_manager, well_id: int, report_id, direction: str):
    from core import report_provenance
    if report_id is not None:
        return report_provenance.build(db_manager, "workbook_report", report_id, direction=direction)
    return report_provenance.build(db_manager, "workbook", well_id, direction=direction)


def _excel_value(value):
    """Keep NULL, numbers and dates typed; metadata belongs in Raw Data."""
    if isinstance(value, datetime) and value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    if isinstance(value, (dict, list, tuple)):
        raise ValueError("Nested source metadata must not be displayed as a measurement")
    return value


def _write_records(sheet, records, fields=None):
    fields = list(fields) if fields is not None else list(dict.fromkeys(
        key for row in records for key, value in row.items()
        if not key.startswith("_") and not key.endswith("_json") and not isinstance(value, (dict, list, tuple))))
    if not fields:
        sheet.append(["No recorded data"])
        return
    sheet.append(fields)
    for row in records:
        sheet.append([_excel_value(row.get(field)) for field in fields])


def _quality_label(summary):
    """Format quality without turning missing/unknown into a numeric zero."""
    score = (summary or {}).get("score")
    status = (summary or {}).get("status", "unknown")
    return "Not assessed — unknown" if score is None else f"{score}% - {status}"


class ProfessionalExportMetadata:
    """Builds professional export metadata as per spec."""

    @staticmethod
    def build(db_manager, well_id: int, section_id: int = None, report_id: int = None) -> Dict[str, Any]:
        well = db_manager.get_well_by_id(well_id) or {}
        if not well:
            raise ValueError("Export well does not exist")

        report = db_manager.get_daily_report_by_id(report_id) if report_id is not None else {}
        if report_id is not None and (not report or report.get("well_id") != well_id):
            raise ValueError("Export report must belong to the selected well")
        report_section_id = report.get("section_id") if report else None
        if report_id is not None and section_id is not None and section_id != report_section_id:
            raise ValueError("Export section must match the selected report's section")
        if section_id is None and report_section_id is not None:
            section_id = report_section_id

        section = {}
        if section_id is not None:
            sections = db_manager.get_sections_by_well(well_id)
            section = next((s for s in sections if s["id"] == section_id), {})
            if not section:
                raise ValueError("Export section must belong to the selected well")

        # Get hierarchy for company/project
        company_name = ""
        project_name = ""
        try:
            from core.database import Well
            with db_manager.session_scope() as session:
                w_obj = session.get(Well, well_id)
                if w_obj and w_obj.project:
                    project_name = w_obj.project.name
                    if w_obj.project.company:
                        company_name = w_obj.project.company.name
        except Exception:
            raise

        # Data quality
        try:
            from core.data_quality import DataQualityService
            dq_service = DataQualityService(db_manager)
            dq_summary = (dq_service.summary(report_id) if report_id is not None else {
                "score": None, "status": "unknown", "unknown_metrics": ["report-scoped quality"],
                "reason": "No report was selected; well-level quality is shown on the Data Quality sheet.",
            })
        except Exception:
            raise

        # Audit
        audit_logs = []
        try:
            audit_logs = db_manager.get_audit_logs(entity_type="daily_report", entity_id=report_id, limit=5) if report_id else []
        except Exception:
            raise

        now_utc = datetime.now(timezone.utc)

        return {
            "Company": company_name or well.get("client", "") or well.get("operator", "") or "",
            "Project": project_name or well.get("project_name", "") or "",
            "Field": well.get("field_name", ""),
            "Well": well.get("name", ""),
            "Section": section.get("name", "") or well.get("section_name", ""),
            "Report Number": report.get("report_number", ""),
            "Report Date": str(report.get("report_date", "")),
            "Revision": report_revision_label(db_manager, report_id),
            "Status": report.get("status", "Draft"),
            "Prepared By": report.get("prepared_by") or NOT_RECORDED_NAME,
            "Checked By": report.get("checked_by") or NOT_RECORDED_NAME,
            "Approved By": report.get("approved_by") or NOT_RECORDED_NAME,
            "Approval Record": approval_record_label(db_manager, report_id),
            "Signature Status": SIGNATURE_STATUS,
            "Template": PROFESSIONAL_TEMPLATE_VERSION,
            "Generated At UTC": now_utc.isoformat(),
            "Timezone": "UTC",
            "Units": "Mixed field units: Mud.mw is pcf; lengths m/in, pressures psi, flow gpm; see column labels",
            "Data Quality": _quality_label(dq_summary),
            "Record Scope": (
                "Selected daily report; Cost and other models without report_id remain whole-well scoped."
                if report_id is not None else
                "Whole well; scalar record getters return the latest available record, while collection sheets return well-scoped records."
            ),
            "Audit ID": f"AUDIT-{well_id}-{report_id or 0}-{now_utc.strftime('%Y%m%d%H%M%S')}",
            "Data Quality Detail": dq_summary,
            "Audit Logs": audit_logs,
            "Well Info": well,
            "Section Info": section,
            "Report Info": report,
        }


class ProfessionalExcelExport:
    """Excel export with all professional sheets."""

    SHEETS = [
        "Executive Summary",
        "Daily Report",
        "Time Logs",
        "Mud",
        "Drilling Parameters",
        "Bit",
        "BHA",
        "Survey",
        "Safety",
        "Logistics",
        "Services",
        "Cost",
        "Data Quality",
        "Validation",
        "Audit",
        "Raw Data",
    ]

    def __init__(self, db_manager):
        self.db = db_manager
        self.direction = "ltr"            # M110: text direction of the workbook (ltr / rtl)
        self.last_provenance = None

    def export(self, well_id: int, output_path: str, report_id: int = None, section_id: int = None) -> bool:
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill

            wb = Workbook()
            wb.remove(wb.active)

            metadata = ProfessionalExportMetadata.build(self.db, well_id, section_id, report_id)

            header_font = Font(bold=True, color="FFFFFF", size=11)
            header_fill = PatternFill("solid", fgColor="2C3E50")
            sub_header_fill = PatternFill("solid", fgColor="3498DB")

            # 1. Executive Summary
            ws = wb.create_sheet("Executive Summary")
            ws["A1"] = "DrillMaster - Professional Export - Intelligence Platform"
            ws["A1"].font = Font(bold=True, size=14)
            row = 3
            for key in ["Company", "Project", "Field", "Well", "Section", "Report Number", "Report Date", "Revision", "Status", "Prepared By", "Checked By", "Approved By", "Approval Record", "Signature Status", "Template", "Generated At UTC", "Timezone", "Units", "Data Quality", "Record Scope", "Audit ID"]:
                ws.cell(row=row, column=1, value=key).font = Font(bold=True)
                ws.cell(row=row, column=2, value=_excel_value(metadata.get(key)))
                row += 1

            # 2. Daily Report
            ws2 = wb.create_sheet("Daily Report")
            report = metadata.get("Report Info", {})
            if report:
                # Nested source snapshots (currently ``header_snapshot``) are lineage metadata, not scalar
                # measurements. Keep them intact on Raw Data; do not let one abort the workbook export.
                headers = [key for key, value in report.items() if not isinstance(value, (dict, list, tuple))]
                for c, h in enumerate(headers, 1):
                    display_header = "mw_pcf (PCF)" if h == "mw_pcf" else h
                    ws2.cell(row=1, column=c, value=display_header).font = header_font
                    ws2.cell(row=1, column=c).fill = header_fill
                for c, h in enumerate(headers, 1):
                    ws2.cell(row=2, column=c, value=_excel_value(report.get(h)))

            # 3. Time Logs
            ws3 = wb.create_sheet("Time Logs")
            try:
                from core.database import TimeLog24H
                with self.db.session_scope() as session:
                    logs = session.query(TimeLog24H).filter(TimeLog24H.report_id == report_id).all() if report_id else []
                    if logs:
                        headers = ["From", "To", "Duration", "Main Phase", "Main Code", "Sub Code", "NPT", "Contractor", "Description"]
                        for c, h in enumerate(headers, 1):
                            ws3.cell(row=1, column=c, value=h).font = header_font
                            ws3.cell(row=1, column=c).fill = header_fill
                        for r, log in enumerate(logs, 2):
                            ws3.cell(row=r, column=1, value=str(log.time_from))
                            ws3.cell(row=r, column=2, value=str(log.time_to))
                            # Unrecorded duration exports as an empty cell, not 0 hours.
                            ws3.cell(row=r, column=3, value=log.duration)
                            ws3.cell(row=r, column=4, value=log.main_phase or "")
                            ws3.cell(row=r, column=5, value=log.main_code or "")
                            ws3.cell(row=r, column=6, value=log.sub_code or "")
                            ws3.cell(row=r, column=7, value="Yes" if log.is_npt else "No")
                            ws3.cell(row=r, column=8, value=log.contractor or "")
                            ws3.cell(row=r, column=9, value=log.activity_description or "")
            except Exception:
                raise

            # 4. Mud
            ws4 = wb.create_sheet("Mud")
            try:
                mud = self.db.get_mud_report(report_id=report_id) if report_id else self.db.get_mud_report(well_id=well_id)
                if mud:
                    mud_export = dict(mud)
                    if "mw" in mud_export:
                        mud_export["mw (PCF)"] = mud_export.pop("mw")
                    _write_records(ws4, [mud_export])
                from core.domain_records import collection_value
                ws_chem = wb.create_sheet("Mud Chemicals")       # M110: always present, with its source
                if not mud:
                    ws_chem.append(["No mud report in scope"])
                else:
                    source = {"mud_report_id": mud.get("id"), "report_id": mud.get("report_id"),
                              "mud_report_date": mud.get("report_date")}
                    chemicals = collection_value(mud.get("chemicals_json"), "chemicals")
                    if report_id is None:
                        ws_chem.append(["Latest mud report of the well only (whole-well export)"])
                    _write_records(ws_chem, [{**source, **row} for row in chemicals] if chemicals else [])
            except Exception:
                raise

            # 5. Drilling Parameters
            ws5 = wb.create_sheet("Drilling Parameters")
            try:
                params = self.db.get_drilling_parameters(report_id=report_id) if report_id else self.db.get_drilling_parameters(well_id=well_id)
                if params:
                    _write_records(ws5, [params])
            except Exception:
                raise

            # 6. Bit
            ws6 = wb.create_sheet("Bit")
            try:
                bit = self.db.get_bit_report(well_id, report_id)
                if bit:
                    from core.domain_records import collection_value
                    _write_records(ws6, collection_value(bit.get("bit_records", bit.get("bit_records_json")), "bits"))
            except Exception:
                raise

            # 7. BHA
            ws7 = wb.create_sheet("BHA")
            try:
                bha = self.db.get_bha_report(well_id, report_id)
                if bha:
                    from core.domain_records import bha_records, BHA_FIELDS
                    configs = bha.get("bha_configs")
                    if isinstance(configs, str):
                        configs = json.loads(configs)
                    if isinstance(configs, dict):
                        rows = [{"Configuration": name, **row} for name, data in configs.items() for row in bha_records(data)]
                        _write_records(ws7, rows, ["Configuration", *BHA_FIELDS])
                    else:
                        _write_records(ws7, bha_records(configs), BHA_FIELDS)
            except Exception:
                raise

            # 8. Survey
            ws8 = wb.create_sheet("Survey")
            try:
                from core.database import SurveyPoint
                with self.db.session_scope() as session:
                    query = session.query(SurveyPoint).filter(SurveyPoint.well_id == well_id)
                    if report_id is not None:
                        query = query.filter(SurveyPoint.report_id == report_id)
                    points = query.order_by(SurveyPoint.md).all()
                    if points and report_id is None:
                        # Well scope: stored derived columns are per-report
                        # frames; recompose from MD/Inc/Azi (M44).
                        from core.report_engine import _composed_surveys, station_record, survey_provenance_note
                        stations, trajectory = _composed_surveys(points)
                        _write_records(ws8, [station_record(st) for st in stations])
                        ws8.cell(row=ws8.max_row + 2, column=1, value=survey_provenance_note(trajectory))
                    elif points:
                        headers = ["MD (m)", "Inc (deg)", "Azi (deg)", "TVD (m)", "North (m)", "East (m)", "VS (m)", "HD (m)", "DLS (deg/30m)", "Tool"]
                        for c, h in enumerate(headers, 1):
                            ws8.cell(row=1, column=c, value=h).font = header_font
                            ws8.cell(row=1, column=c).fill = header_fill
                        for r, p in enumerate(points, 2):
                            ws8.cell(row=r, column=1, value=p.md)
                            ws8.cell(row=r, column=2, value=p.inc)
                            ws8.cell(row=r, column=3, value=p.azi)
                            ws8.cell(row=r, column=4, value=p.tvd)
                            ws8.cell(row=r, column=5, value=p.north)
                            ws8.cell(row=r, column=6, value=p.east)
                            ws8.cell(row=r, column=7, value=p.vs)
                            ws8.cell(row=r, column=8, value=p.hd)
                            ws8.cell(row=r, column=9, value=p.dls)
                            ws8.cell(row=r, column=10, value=p.tool)
            except Exception:
                raise

            # 9. Safety
            ws9 = wb.create_sheet("Safety")
            try:
                safety = self.db.get_safety_report(well_id=well_id, report_id=report_id)
                if safety:
                    _write_records(ws9, [safety])
            except Exception:
                raise

            # 10. Logistics
            ws10 = wb.create_sheet("Logistics")
            try:
                from core.database import BulkMaterials
                with self.db.session_scope() as session:
                    query = session.query(BulkMaterials).filter(BulkMaterials.well_id == well_id)
                    if report_id is not None:
                        query = query.filter(BulkMaterials.report_id == report_id)
                    bulks = query.all()
                    if bulks:
                        ws10.cell(row=1, column=1, value="Bulk Materials").font = header_font
                        ws10.cell(row=1, column=1).fill = sub_header_fill
                        headers = ["Material", "Initial", "Received", "Used", "Current", "Unit", "Date"]
                        for c, h in enumerate(headers, 1):
                            ws10.cell(row=2, column=c, value=h).font = header_font
                            ws10.cell(row=2, column=c).fill = header_fill
                        for r, b in enumerate(bulks, 3):
                            ws10.cell(row=r, column=1, value=b.material_name)
                            ws10.cell(row=r, column=2, value=b.initial_stock)
                            ws10.cell(row=r, column=3, value=b.received)
                            ws10.cell(row=r, column=4, value=b.used)
                            ws10.cell(row=r, column=5, value=b.current_stock)
                            ws10.cell(row=r, column=6, value=b.unit or "")
                            ws10.cell(row=r, column=7, value=b.report_date)
            except Exception:
                raise

            # 11. Services
            ws11 = wb.create_sheet("Services")
            try:
                services = self.db.get_service_companies(well_id=well_id, report_id=report_id)
                if services:
                    headers = list(services[0].keys()) if services else []
                    for c, h in enumerate(headers, 1):
                        ws11.cell(row=1, column=c, value=h).font = header_font
                        ws11.cell(row=1, column=c).fill = header_fill
                    for r, svc in enumerate(services, 2):
                        for c, h in enumerate(headers, 1):
                            ws11.cell(row=r, column=c, value=_excel_value(svc.get(h)))
            except Exception:
                raise

            # 12. Cost
            # CostRecord has no report_id: cost rows are well-scoped even when
            # a daily report is selected. Keep that scope visible in the sheet.
            ws12 = wb.create_sheet("Cost")
            costs = self.db.get_cost_records(well_id)
            if costs:
                headers = list(costs[0].keys()) + ["Export Scope"]
                for c, h in enumerate(headers, 1):
                    ws12.cell(row=1, column=c, value=h).font = header_font
                    ws12.cell(row=1, column=c).fill = header_fill
                for r, cost in enumerate(costs, 2):
                    for c, h in enumerate(headers, 1):
                        value = ("Whole well — CostRecord has no report_id"
                                 if h == "Export Scope" else _excel_value(cost.get(h)))
                        ws12.cell(row=r, column=c, value=value)
            else:
                ws12.cell(row=1, column=1, value="No cost records returned for whole-well scope")

            # 13. Data Quality
            ws13 = wb.create_sheet("Data Quality")
            from core.data_quality import DataQualityService
            dq = DataQualityService(self.db)
            scope = "Report" if report_id is not None else "Well"
            summary = dq.summary(report_id) if report_id is not None else dq.for_well(well_id)
            if isinstance(summary, dict):
                quality_metrics = summary.get("metrics", [])
                overall_score = summary.get("score")
            else:
                from dataclasses import asdict
                quality_metrics = [asdict(metric) for metric in summary]
                overall_score = None  # mixed well-level metrics are not averaged here
            headers = ["Scope", "Metric", "Value", "Status", "Detail"]
            for c, h in enumerate(headers, 1):
                ws13.cell(row=1, column=c, value=h).font = header_font
                ws13.cell(row=1, column=c).fill = header_fill
            for r, metric in enumerate(quality_metrics, 2):
                values = [scope, metric.get("name", ""), metric.get("value"),
                          metric.get("status", ""), metric.get("detail", "")]
                for c, value in enumerate(values, 1):
                    ws13.cell(row=r, column=c, value=value)
            ws13.cell(row=len(quality_metrics) + 3, column=1, value=f"{scope} Overall Score").font = Font(bold=True)
            ws13.cell(row=len(quality_metrics) + 3, column=2, value=overall_score)

            # 14. Validation
            ws14 = wb.create_sheet("Validation")
            ws14.cell(row=1, column=1, value="Validation Rules (rule list only; this export does not run them)").font = header_font
            ws14.cell(row=1, column=1).fill = header_fill
            validations = [
                "Well name required - MISSING_INPUT",
                "Report date required - MISSING_INPUT",
                "Depth cannot be negative",
                "Time log total must equal 24h",
                "Overlap detection",
                "Gap detection",
                "Duplicate MD detection",
                "Non-monotonic MD detection",
                "Negative stock check",
                "BOP working pressure required - critical",
            ]
            for r, v in enumerate(validations, 2):
                ws14.cell(row=r, column=1, value=v)

            # 15. Audit
            ws15 = wb.create_sheet("Audit")
            audit_logs = metadata.get("Audit Logs", [])
            if audit_logs:
                headers = list(audit_logs[0].keys()) if audit_logs else ["No audit logs"]
                for c, h in enumerate(headers, 1):
                    ws15.cell(row=1, column=c, value=h).font = header_font
                    ws15.cell(row=1, column=c).fill = header_fill
                for r, log in enumerate(audit_logs, 2):
                    for c, h in enumerate(headers, 1):
                        ws15.cell(row=r, column=c, value=str(log.get(h, ""))[:1000])

            # 16. Raw Data
            ws16 = wb.create_sheet("Raw Data")
            ws16.cell(row=1, column=1, value="Raw import data preserved for lineage").font = header_font
            ws16.cell(row=1, column=1).fill = header_fill

            # Complete report-scoped sections omitted by the old 16-sheet export.
            from core import database as models
            from core.domain_records import collection_value, named_record, FORMATION_FIELDS, DOWNHOLE_FIELDS
            for title, model in (("POB", models.ServiceCompanyPOB), ("Fuel Water", models.FuelWaterInventory),
                    ("Equipment", models.EquipmentLog), ("Lookahead", models.SevenDaysLookahead),
                    ("BOP", models.BOPComponent), ("Waste", models.WasteRecord),
                    ("Casing", models.CasingReport), ("Cement", models.CementReport),
                    ("Morning Operations", models.TimeLogMorning)):
                filters = {"well_id": well_id} if hasattr(model, "well_id") else {}
                if report_id is not None:
                    filters["report_id"] = report_id
                elif not hasattr(model, "well_id"):
                    continue  # never export other wells' unscoped operations
                _write_records(wb.create_sheet(title), self.db.generic_get_list(model, filters))
            for title, model, key, fields in (("Formations", models.FormationReport, "formations_json", FORMATION_FIELDS),
                    ("Downhole Equipment", models.DownholeEquipment, "equipment_data_json", DOWNHOLE_FIELDS)):
                filters = {"well_id": well_id}
                if report_id is not None:
                    filters["report_id"] = report_id
                rows = [named_record(row, fields) for item in self.db.generic_get_list(model, filters)
                        for row in collection_value(item.get(key), key)]
                _write_records(wb.create_sheet(title), rows, fields)
            # Explicit raw/audit sheet, chunked losslessly below Excel's cell limit.
            # Do not truncate lineage to 1000/32000 characters or claim an empty
            # 'Raw Data' sheet contains the original source.
            ws16.append(["Entity", "Scope", "Record ID", "JSON chunk (concatenate in row order)"])
            with self.db.session_scope() as session:
                for mapper in sorted(models.Base.registry.mappers, key=lambda m: m.class_.__name__):
                    model = mapper.class_
                    if model is models.DailyReport:
                        query = session.query(model).filter(model.well_id == well_id)
                        if report_id is not None:
                            query = query.filter(model.id == report_id)
                        record_scope = "selected report" if report_id is not None else "whole well"
                    elif hasattr(model, "report_id"):
                        query = session.query(model).join(models.DailyReport, model.report_id == models.DailyReport.id).filter(models.DailyReport.well_id == well_id)
                        if report_id is not None:
                            query = query.filter(model.report_id == report_id)
                            record_scope = "selected report"
                        else:
                            record_scope = "whole well"
                    elif model is models.CostRecord:
                        query = session.query(model).filter(model.well_id == well_id)
                        record_scope = "whole well; CostRecord has no report_id"
                    elif model is models.AuditLog and report_id is not None:
                        query = session.query(model).filter(model.entity_type == "daily_report", model.entity_id == report_id)
                        record_scope = "selected report audit"
                    else:
                        continue
                    for record in query.order_by(model.id).all():
                        raw = json.dumps({col.name: getattr(record, col.name) for col in model.__table__.columns}, ensure_ascii=False, default=str)
                        for start in range(0, len(raw), 30000):
                            ws16.append([model.__name__, record_scope, record.id, raw[start:start + 30000]])
            for sheet in wb:
                sheet.freeze_panes = "A2"
                for row in sheet:
                    for cell in row:
                        if isinstance(cell.value, (date, datetime)):
                            cell.number_format = "yyyy-mm-dd hh:mm" if isinstance(cell.value, datetime) else "yyyy-mm-dd"
                        if isinstance(cell.value, str) and cell.value.startswith("="):
                            cell.data_type = "s"  # preserve literal user text, not an executable Excel formula
            wb.save(output_path)
            from core import report_provenance
            self.last_provenance = _provenance(self.db, well_id, report_id, self.direction)
            report_provenance.add_sheet(output_path, self.last_provenance)     # M110: M93 provenance sheet
            logger.info(f"Professional Excel export saved: {output_path} with {len(wb.sheetnames) + 1} sheets")
            return True

        except Exception as e:
            logger.error(f"Professional Excel export failed: {e}", exc_info=True)
            return False


class ProfessionalPDFExport:
    """PDF export with Header, Logo, Footer, Page Number, Watermark, Revision, Approval, Tables, Charts, Signature, Data Quality."""

    def __init__(self, db_manager):
        self.db = db_manager
        self.direction = "ltr"            # M110
        self.last_provenance = None

    def export(self, well_id: int, output_path: str, report_id: int = None, section_id: int = None) -> bool:
        try:
            from PySide6.QtGui import QTextDocument, QPageSize, QPageLayout
            from PySide6.QtCore import QMarginsF
            from PySide6.QtPrintSupport import QPrinter
            from core.text_utils import wrap_html

            import html as _html
            raw = ProfessionalExportMetadata.build(self.db, well_id, section_id, report_id)
            # M110: every value is escaped (report text such as "<b>" or "&" is shown, never interpreted)
            metadata = {k: (_html.escape(str(v)) if isinstance(v, (str, int, float)) and not isinstance(v, bool)
                            else v) for k, v in raw.items()}
            # M110 (D29): was metadata.get('Report Info', {{}}) inside the f-string - a set holding a dict,
            # so every professional PDF export raised TypeError before writing anything.
            report_info = raw.get("Report Info") if isinstance(raw.get("Report Info"), dict) else {}

            html = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8">
<style>
@page {{ margin: 15mm; size: A4; }}
body {{ font-family: Arial, Helvetica, sans-serif; font-size: 9pt; color: #2c3e50; }}
.header {{ background: #2c3e50; color: white; padding: 10px; border-radius: 4px; margin-bottom: 10px; }}
.header h1 {{ margin: 0; font-size: 16pt; }}
.header .meta {{ font-size: 8pt; opacity: 0.8; }}
.footer {{ margin-top: 20px; padding-top: 10px; border-top: 2px solid #2c3e50; font-size: 7pt; color: #999; text-align: center; }}
.watermark {{ position: fixed; top: 40%; left: 20%; font-size: 60pt; color: rgba(0,0,0,0.04); transform: rotate(-30deg); z-index: -1; }}
.table {{ width: 100%; border-collapse: collapse; margin: 10px 0; font-size: 8pt; }}
.table th {{ background: #2c3e50; color: white; padding: 6px; }}
.table td {{ padding: 4px 6px; border: 1px solid #ddd; }}
.section-title {{ background: #3498db; color: white; padding: 6px 10px; font-weight: bold; margin: 15px 0 5px 0; border-radius: 3px; }}
.signature {{ margin-top: 40px; display: flex; justify-content: space-between; }}
.signature div {{ width: 30%; border-top: 1px solid #2c3e50; padding-top: 5px; text-align: center; font-size: 8pt; }}
</style></head><body>
<div class="watermark">{metadata.get('Status','')}</div>
<div class="header">
<h1>📋 DrillMaster Professional Report - {metadata.get('Well','')} </h1>
<div class="meta">
Company: {metadata.get('Company','')} | Project: {metadata.get('Project','')} | Field: {metadata.get('Field','')} | Well: {metadata.get('Well','')} | Section: {metadata.get('Section','')} | Report #{metadata.get('Report Number','')} | Date: {metadata.get('Report Date','')} | Revision: {metadata.get('Revision','')} | Status: {metadata.get('Status','')} | Scope: {metadata.get('Record Scope','')} | Generated: {metadata.get('Generated At UTC','')} | Timezone: {metadata.get('Timezone','')} | Units: {metadata.get('Units','')} | Data Quality: {metadata.get('Data Quality','')} | Audit ID: {metadata.get('Audit ID','')}
</div>
</div>

<div class="section-title">Names as recorded — not an approval</div>
<table class="table">
<tr><th>Role</th><th>Name</th></tr>
<tr><td>Prepared By</td><td>{metadata.get('Prepared By','')}</td></tr>
<tr><td>Checked By</td><td>{metadata.get('Checked By','')}</td></tr>
<tr><td>Approved By</td><td>{metadata.get('Approved By','')}</td></tr>
<tr><td>Approval record</td><td>{metadata.get('Approval Record','')}</td></tr>
<tr><td>Signature status</td><td>{metadata.get('Signature Status','')}</td></tr>
</table>

<div class="section-title">Data Quality</div>
<p>{metadata.get('Data Quality','')}</p>

<div class="section-title">Report Data</div>
<p>Well: {metadata.get('Well','')} - Depth: {_html.escape(str(report_info.get('depth_2400','')))}m - Summary: {_html.escape(wrap_html(str(report_info.get('summary',''))[:500]))}</p>


<div class="footer">
Generated by DrillMaster Intelligence Platform | {metadata.get('Generated At UTC','')} | Audit ID: {metadata.get('Audit ID','')} | Page 1 | Data Quality: {metadata.get('Data Quality','')}
</div>
</body></html>
"""

            printer = QPrinter(QPrinter.HighResolution)
            printer.setOutputFormat(QPrinter.PdfFormat)
            printer.setOutputFileName(output_path)
            printer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
            printer.setPageMargins(QMarginsF(15, 15, 15, 15), QPageLayout.Unit.Millimeter)

            from core import report_provenance
            self.last_provenance = _provenance(self.db, well_id, report_id, self.direction)
            html = report_provenance.attach(html, self.last_provenance)        # M110: banner + provenance
            self.last_html = html
            doc = QTextDocument()
            doc.setHtml(html)
            doc.print_(printer)

            logger.info(f"Professional PDF export saved: {output_path}")
            return True

        except Exception as e:
            logger.error(f"Professional PDF export failed: {e}", exc_info=True)
            return False
