"""The shared import catalogs are core data, not a Qt dialog dependency."""
from pathlib import Path


def test_field_labels_and_contractor_hints_are_available_from_core():
    from core.import_catalogs import FIELD_LABELS, NPT_CONTRACTOR_MAP

    assert FIELD_LABELS["well_info.name"] == "Well Name"
    assert FIELD_LABELS["daily_report.report_date"] == "Report Date"
    assert NPT_CONTRACTOR_MAP["rr"] == "Rig Contractor"
    assert NPT_CONTRACTOR_MAP["f-mwd"] == "Directional Company"


def test_code_resolver_retains_default_activity_mapping_and_npt_behavior():
    from core.import_catalogs import CodeResolver

    assert CodeResolver.resolve_main_code("2.0") == "2 - Drilling"
    assert CodeResolver.resolve_sub_code("1", "2") == "2.1 - Vertical Drilling"
    assert CodeResolver.guess_contractor("RR-PUMP") == "Rig Contractor"
    assert CodeResolver.guess_contractor("F-MWD-TOOL") == "Directional Company"
    assert CodeResolver.guess_contractor("unmapped-vendor") == ""


def test_code_resolver_configure_catalog_restores_defaults_and_extends():
    from core.import_catalogs import CodeResolver, MAIN_CODE_MAP, SUB_CODE_MAP

    try:
        CodeResolver.configure_catalog({"2": "Vendor Drilling"}, {"2.1": "Vendor rotate"})
        assert CodeResolver.resolve_main_code("2") == "2 - Vendor Drilling"
        assert CodeResolver.resolve_sub_code("1", "2") == "2.1 - Vendor rotate"
    finally:
        CodeResolver.configure_catalog({}, {})
    assert MAIN_CODE_MAP["2"] == "Drilling"
    assert SUB_CODE_MAP["2.1"] == "Vertical Drilling"


def test_catalog_module_has_no_qt_or_dialog_import():
    source = (Path(__file__).resolve().parents[1] / "core" / "import_catalogs.py").read_text(encoding="utf-8")
    assert "PySide6" not in source
    assert "smart_template_dialog" not in source
