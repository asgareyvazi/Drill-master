"""M570: real MainWindow journey for the read-only WITSML pilot (SYNTHETIC loopback mock store, real HTTP transport).

Trajectory tab → Survey revisions → "Import from WITSML (read-only pilot)…" for the selected well: preview, review,
import as an immutable survey revision; the password is not stored; switching wells leaves the open dialog bound to
the well it was opened for. Linux offscreen Qt (not Windows or desktop acceptance).
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

from test_m70_selection_audit import _pump, window  # noqa: F401  (module fixture reused)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "witsml"))

from mock_store import UIDS, MockStore  # noqa: E402

SECRET = "Syn-Journey-Pw-5521"


def test_witsml_pilot_from_the_survey_revisions_panel(window):  # noqa: F811
    from core import survey_revisions as sr

    win, db, ids = window
    store = MockStore(password=SECRET, page_size=8)
    url = store.start()
    dialog = None
    try:
        win.navigate_to({"type": "well", "id": ids["alpha"]})
        _pump(0.4)
        win.tab_widget.setCurrentWidget(win.trajectory_widget)      # hidden tabs apply the selection when shown
        win.trajectory_widget.show_viewer()
        _pump(0.4)
        panel = win.trajectory_widget.viewer_tab.survey_revisions
        assert panel.well_id == ids["alpha"] and panel.witsml_btn.isEnabled()
        before = len(sr.list_revisions(db, ids["alpha"]))
        panel.witsml_btn.click()
        _pump(0.2)
        from dialogs.witsml_import_dialog import WitsmlImportDialog

        dialog = panel.findChild(WitsmlImportDialog, "witsmlImportDialog")
        assert dialog.isVisible() and not dialog.import_btn.isEnabled()
        dialog.url_edit.setText(url)
        dialog.user_edit.setText("syn")
        dialog.password_edit.setText(SECRET)
        dialog.uid_well.setText(UIDS["uid_well"])
        dialog.uid_wellbore.setText(UIDS["uid_wellbore"])
        dialog.uid_traj.setText(UIDS["uid"])
        dialog.timeout.setValue(5.0)
        dialog.preview_btn.click()
        _pump(0.2)
        assert dialog.table.rowCount() == 25 and "4 page(s)" in dialog.summary.text()
        assert "not real-time" in dialog.summary.text()
        assert not dialog.import_btn.isEnabled()                    # not reviewed, no references declared yet
        dialog.reviewed.setChecked(True)
        dialog.azimuth.setCurrentIndex(dialog.azimuth.findData("grid"))
        assert not dialog.import_btn.isEnabled()                    # datum still missing (never inferred)
        dialog.datum.setText("RKB")
        assert dialog.import_btn.isEnabled()

        # the user switches wells while the dialog is open: the dialog stays bound to alpha
        win.navigate_to({"type": "well", "id": ids["twin_1"]})
        _pump(0.4)
        assert panel.well_id == ids["twin_1"]
        twin_before = len(sr.list_revisions(db, ids["twin_1"]))
        dialog.import_btn.click()
        _pump(0.2)
        assert dialog.saved is not None and dialog.saved["well_id"] == ids["alpha"]
        assert len(sr.list_revisions(db, ids["alpha"])) == before + 1
        assert len(sr.list_revisions(db, ids["twin_1"])) == twin_before
        assert dialog.saved["source_type"] == "witsml" and "Imported as survey revision" in dialog.status.text()
        dialog.reject()
        _pump(0.2)
        assert dialog.password_edit.text() == ""
        con = sqlite3.connect(db.db_path)
        try:
            assert SECRET not in "\n".join(con.iterdump())
        finally:
            con.close()
        assert all(r["auth_ok"] for r in store.requests)
    finally:
        if dialog is not None:
            dialog.deleteLater()
        store.stop()
        _pump(0.1)
