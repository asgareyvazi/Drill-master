"""Headless value rendering contract for the reusable SmartTable pilot."""
import math

from ui.smart_table import table_cell_text


def test_smart_table_display_preserves_zero_and_null_semantics():
    assert table_cell_text(None) == "—"
    assert table_cell_text(0) == "0"
    assert table_cell_text(0.0) == "0.0"
    assert table_cell_text(False) == "No"
    assert table_cell_text(True) == "Yes"


def test_smart_table_does_not_render_nonfinite_measurements_as_values():
    assert table_cell_text(math.nan) == "Invalid"
    assert table_cell_text(math.inf) == "Invalid"
    assert table_cell_text(12.5) == "12.5"
    assert table_cell_text("  ") == "—"
