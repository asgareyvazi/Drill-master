"""M686: the UI scale audit runs on a SYNTHETIC database, measures every target at 1.0x and 1.8x, restores the
application font, and the new W14 v2 dialog fits a 1920 px reference screen at 1.8x (Linux offscreen metrics; not a
Windows width and not a budget - the M352 ratchet stays the only layout budget)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "quality"))

import ui_scale_audit_m686 as audit  # noqa: E402


def test_audit_measures_every_target_at_both_scales_and_restores_the_font():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    before = app.font().pointSizeF()
    report = audit.measure()
    assert app.font().pointSizeF() == before
    assert set(report["widths"]) >= {"w13_tab", "w13_finder_toolbar", "w13_case_bar_toolbar", "w14_program_dialog",
                                     "m352:knowledge_assistant", "m352:well_architecture_panel",
                                     "m352:calculation_history"}
    for name, row in report["widths"].items():
        assert 0 < row["1.0x_px"] <= row["1.8x_px"], name
    assert report["widths"]["w14_program_dialog"]["exceeds_reference_at_1.8x"] is False
    assert "no budget enforced" in report["note"]
