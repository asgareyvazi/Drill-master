"""M686: the UI scale audit runs on a SYNTHETIC database, measures every target at 1.0x and 1.8x, restores the
application font, and every in-scope target fits a 1920 px reference screen at 1.8x (Linux offscreen metrics; not a
Windows width and not a budget - the M352 ratchet stays the only layout budget). The frozen W14 v2 program dialog
(PROG-PROC, PRODUCT_SCOPE.md) is measured only when DRILLMASTER_TEST_OUT_OF_SCOPE=1 is set."""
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
    assert set(report["widths"]) >= {"w13_tab", "w13_finder_toolbar", "w13_case_bar_toolbar",
                                     "m352:knowledge_assistant", "m352:well_architecture_panel",
                                     "m352:calculation_history"}
    for name, row in report["widths"].items():
        assert 0 < row["1.0x_px"] <= row["1.8x_px"], name
    if "w14_program_dialog" in report["widths"]:  # frozen Prog-Proc target; measured only under DRILLMASTER_TEST_OUT_OF_SCOPE=1
        assert report["widths"]["w14_program_dialog"]["exceeds_reference_at_1.8x"] is False
    assert "no budget enforced" in report["note"]


def test_button_and_widget_styles_scale_repeatedly_from_authored_css():
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication, QLabel, QWidget

    from core.ui_scale import apply_font_scale, install_application_font_scaling
    from ui.utils import create_styled_button

    app = QApplication.instance() or QApplication([])
    install_application_font_scaling(app)
    original = QFont(app.font())
    host = QWidget()
    try:
        base = QFont(original)
        base.setPointSizeF(9.0)
        app.setFont(base)
        small = create_styled_button("Small", size="small")
        normal = create_styled_button("Normal", size="normal")
        large = create_styled_button("Large", size="large")
        for button in (small, normal, large):
            button.setParent(host)
        assert "font-size: 7.5pt" in small.styleSheet()
        assert "font-size: 8.25pt" in normal.styleSheet()
        assert "font-size: 9.75pt" in large.styleSheet()
        first = large.styleSheet()
        assert apply_font_scale(large) == 0
        assert large.styleSheet() == first

        enlarged = QFont(base)
        enlarged.setPointSizeF(18.0)
        app.setFont(enlarged)
        app.processEvents()
        assert "font-size: 15pt" in small.styleSheet()
        assert "font-size: 16.5pt" in normal.styleSheet()
        assert "font-size: 19.5pt" in large.styleSheet()
        enlarged_css = large.styleSheet()
        assert apply_font_scale(host) == 0
        assert large.styleSheet() == enlarged_css

        from core.ui_scale import stylesheet_changed

        label = QLabel("Dynamic style", host)
        label.setStyleSheet("QLabel { color: #123456; font-size: 14px; padding: 2px; }")
        stylesheet_changed(label)
        assert "font-size: 21pt" in label.styleSheet()
        assert "color: #123456" in label.styleSheet()
        label.setStyleSheet("QLabel { color: #654321; font-size: 8px; padding: 2px; }")
        stylesheet_changed(label)
        assert "font-size: 12pt" in label.styleSheet()
        app.setFont(base)
        app.processEvents()
        assert "font-size: 6pt" in label.styleSheet()
        assert "color: #654321" in label.styleSheet()
    finally:
        app.setFont(original)
        app.processEvents()
        host.deleteLater()
        app.processEvents()
