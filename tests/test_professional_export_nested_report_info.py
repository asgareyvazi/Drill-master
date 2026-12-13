"""Regression test for nested DDR source metadata in the professional workbook export.

Synthetic SQLite only; a nested header snapshot belongs in Raw Data, not in the scalar Daily Report sheet.
"""
from __future__ import annotations

import json
from datetime import date

from openpyxl import load_workbook

from core.database import Company, DailyReport, Project, Section, Well
from core.professional_export import ProfessionalExcelExport
from tests.synthetic_operations import make_file_database


def test_nested_header_snapshot_is_kept_in_raw_data_without_aborting_export(tmp_path):
    manager = make_file_database(tmp_path / "professional-export.sqlite")
    try:
        with manager.session_scope() as session:
            company = Company(name="SYN Co", code="SYN-EXPORT")
            session.add(company)
            session.flush()
            project = Project(name="SYN Project", code="SYN-EXPORT", company_id=company.id)
            session.add(project)
            session.flush()
            well = Well(name="SYN-WELL", code="SYN-EXPORT", project_id=project.id)
            session.add(well)
            session.flush()
            section = Section(name="SYN Section", well_id=well.id)
            session.add(section)
            session.flush()
            snapshot = {"well_name": "SYN-WELL", "rig_name": "SYN-RIG", "operator": "SYN Operator"}
            report = DailyReport(
                well_id=well.id,
                section_id=section.id,
                report_date=date(2026, 1, 2),
                report_number=7,
                depth_0000=0,
                depth_2400=1234.5,
                header_snapshot=snapshot,
            )
            session.add(report)
            session.flush()
            well_id, report_id = well.id, report.id

        output = tmp_path / "professional.xlsx"
        exporter = ProfessionalExcelExport(manager)
        assert exporter.export(well_id, str(output), report_id=report_id)

        workbook = load_workbook(output, read_only=True, data_only=True)
        try:
            daily_report_headers = next(workbook["Daily Report"].iter_rows(values_only=True))
            assert "header_snapshot" not in daily_report_headers
            raw_rows = list(workbook["Raw Data"].iter_rows(values_only=True))
            daily_report_json = next(row[3] for row in raw_rows if row and row[0] == "DailyReport")
            assert json.loads(daily_report_json)["header_snapshot"] == snapshot
            provenance = list(workbook["Provenance"].iter_rows(values_only=True))
            assert provenance[0] == ("status", "UNSIGNED — NOT RELEASE-APPROVED — NOT FIELD-ACCEPTED")
        finally:
            workbook.close()
    finally:
        manager.close()
