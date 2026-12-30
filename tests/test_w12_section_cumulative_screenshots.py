"""Real offscreen Qt screenshots of the W12 pilot at two target desktop sizes.

The screenshots are generated only by the source CI job (with real Qt system
libraries) and uploaded as build artifacts; no pre-rendered image is checked
in or treated as acceptance evidence by itself.
"""
from __future__ import annotations

import os
from pathlib import Path
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets", reason="requires real Qt libraries", exc_type=ImportError)
from test_m70_selection_audit import window  # noqa: E402,F401 (real synthetic MainWindow fixture)


pytestmark = pytest.mark.skipif(
    os.environ.get("DRILLMASTER_CAPTURE_UI") != "1",
    reason="UI screenshot capture is enabled only in the source Qt CI job",
)


def test_w12_section_depth_pilot_screenshots(window):  # noqa: F811
    from PySide6.QtWidgets import QApplication

    win, _db, ids = window
    page = win.analysis_widget
    win.navigate_to({"type": "well", "id": ids["alpha"]})
    win.tab_widget.setCurrentWidget(page)
    page.analysis_tabs.setCurrentWidget(page.daily_tab)
    page.update_all_data()

    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        QApplication.processEvents()
        if page.section_depth_table.rowCount() >= 2:
            break
        time.sleep(0.05)
    assert page.section_depth_table.rowCount() >= 2, "synthetic DDR rows did not reach the W12 table"

    output = Path("artifacts/ui")
    output.mkdir(parents=True, exist_ok=True)
    original_size = win.size()
    try:
        for width, height in ((1366, 768), (1920, 1080)):
            win.resize(width, height)
            win.show()
            QApplication.processEvents()
            time.sleep(0.15)
            image = win.grab()
            assert not image.isNull()
            assert (image.width(), image.height()) == (width, height)
            target = output / f"w12-section-depth-{width}x{height}.png"
            assert image.save(str(target), "PNG")
            assert target.stat().st_size > 10_000
    finally:
        win.resize(original_size)
        QApplication.processEvents()
