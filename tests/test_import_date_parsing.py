"""One shared conservative parser owns workbook and service report-date normalization."""
from datetime import date, datetime

import pytest

from openpyxl import Workbook

from core.ddr_import_service import DDRImportService
from core.excel_intelligence import ExcelIntelligence
from core.import_dates import parse_report_date


@pytest.mark.parametrize("raw, expected", [
    (date(2026, 4, 7), "2026-04-07"),
    (datetime(2026, 4, 7, 18, 30), "2026-04-07"),
    ("Report date: 2026/4/7", "2026-04-07"),
    ("7 Apr 2026", "2026-04-07"),
    ("31/01/2026", "2026-01-31"),
    ("01/31/2026", "2026-01-31"),
    ("01/02/2026", None),  # ambiguous numeric date: do not guess
    ("2026-02-30", None),  # invalid calendar date remains unknown
    ("not a date", None),
    (None, None),
])
def test_shared_report_date_parser_is_conservative(raw, expected):
    assert parse_report_date(raw) == expected
    assert DDRImportService._coerce_report_date_value(raw) == expected


def test_excel_date_scan_uses_the_same_conservative_parser():
    workbook = Workbook()
    sheet = workbook.active
    sheet["A1"], sheet["B1"] = "Report Date", "31/01/2026"
    reader = ExcelIntelligence.__new__(ExcelIntelligence)
    reader.workbook = workbook
    assert reader._scan_workbook_for_report_date()["value"] == "2026-01-31"

    sheet["B1"] = "01/02/2026"
    assert reader._scan_workbook_for_report_date() is None
