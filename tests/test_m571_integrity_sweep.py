"""M571-M575: well integrity sweep (read-only), cross-service replay, well isolation and security re-checks.

SYNTHETIC records: M538 / M475 cases and a survey revision on one well, a case on a second well, and a tampered
stored result. The sweep must re-check exactly the selected well's records, report the tampered one, write nothing,
and escape stored text in its report.
"""
from __future__ import annotations

import inspect
import json
import os
import sqlite3

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from core import calculation_history as ch  # noqa: E402
from core import drilloff_robust as dr  # noqa: E402
from core import hydraulics_hb_annulus_exact as ex  # noqa: E402
from core import integrity_sweep as isw  # noqa: E402
from core import method_catalogue as mc  # noqa: E402
from core import survey_revisions as sr  # noqa: E402
from tests.test_m475_drilloff_robust import PARAMS, steps  # noqa: E402
from tests.test_m73_contracts_history import db  # noqa: E402,F401

EXACT = {"hole_id_in": 8.5, "pipe_od_in": 5.0, "length_ft": 1000.0, "flow_rate_gpm": 50.0, "density_ppg": 10.0,
         "tau0_lbf_100ft2": 5.0, "k_lbf_sn_100ft2": 1.0, "n_index": 0.6}


def _second_well(db):  # noqa: F811
    from core.database import Well

    with db.session_scope() as s:
        first = s.get(Well, db.test_well_id)
        other = Well(name="SYN-C-02 <b>x</b>", code="SYN-C-02", project_id=first.project_id)
        s.add(other)
        s.flush()
        return other.id


def _world(db):  # noqa: F811
    other = _second_well(db)
    a1 = ex.save_case(db, ex.evaluate(EXACT), well_id=db.test_well_id)
    a2 = dr.save_case(db, dr.evaluate(PARAMS, steps()), well_id=db.test_well_id)
    rev = sr.save_revision(db, db.test_well_id, [{"md": 0, "inc": 0, "azi": 0}, {"md": 300, "inc": 5, "azi": 40}],
                           azimuth_reference="grid", depth_datum="RKB")
    b1 = ex.save_case(db, ex.evaluate({**EXACT, "flow_rate_gpm": 60.0}), well_id=other)
    return other, a1, a2, rev, b1


def _dump(db):  # noqa: F811
    con = sqlite3.connect(db.db_path)
    try:
        return "\n".join(con.iterdump())
    finally:
        con.close()


def test_sweep_checks_only_the_selected_well_and_writes_nothing(db):  # noqa: F811
    other, a1, a2, rev, b1 = _world(db)
    before = _dump(db)
    report = isw.sweep(db, db.test_well_id)
    assert _dump(db) == before                                              # read-only
    keys = {r["key"] for r in report["rows"]}
    assert keys == {f"calculation_cases:{a1['id']}", f"calculation_cases:{a2['id']}", f"survey_revisions:{rev['id']}"}
    assert all(r["well_id"] == db.test_well_id for r in report["rows"])
    assert report["counts"] == {"MATCH": 3} and report["attention"] == 0 and not report["truncated"]
    assert report["isolation_breaches"] == 0 and len(report["rows_sha256"]) == 64
    assert isw.sweep(db, other)["rows"][0]["key"] == f"calculation_cases:{b1['id']}"
    assert "3 record(s) re-checked, nothing written - MATCH 3; 0 need attention" in isw.summary_line(report)


def test_a_tampered_result_is_reported_not_repaired(db):  # noqa: F811
    _other, a1, *_ = _world(db)
    con = sqlite3.connect(db.db_path)
    try:
        row = con.execute("SELECT results FROM calculation_cases WHERE id=?", (a1["id"],)).fetchone()[0]
        names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND "
                                            "tbl_name='calculation_cases'")]
        for name in names:
            con.execute(f"DROP TRIGGER {name}")
        stored = json.loads(row)
        stored["gradient_psi_ft"]["value"] = stored["gradient_psi_ft"]["value"] * 1.5
        con.execute("UPDATE calculation_cases SET results=? WHERE id=?", (json.dumps(stored), a1["id"]))
        con.commit()
    finally:
        con.close()
    report = isw.sweep(db, db.test_well_id)
    tampered = next(r for r in report["rows"] if r["key"] == f"calculation_cases:{a1['id']}")
    assert tampered["status"] not in isw.OK_STATUSES and report["attention"] == 1
    con = sqlite3.connect(db.db_path)
    try:
        kept = json.loads(con.execute("SELECT results FROM calculation_cases WHERE id=?", (a1["id"],)).fetchone()[0])
        assert kept == stored                                                   # nothing repaired
    finally:
        con.close()


def test_isolation_breach_is_refused_not_counted(db, monkeypatch):  # noqa: F811
    other, a1, a2, rev, b1 = _world(db)
    real = ch.load_history

    def leaky(db_, **kw):                       # a defective loader that ignores the well filter
        kw.pop("well_id", None)
        return real(db_, **kw)

    monkeypatch.setattr(ch, "load_history", leaky)
    report = isw.sweep(db, db.test_well_id)
    breach = [r for r in report["rows"] if r["status"] == isw.ISOLATION_BREACH]
    assert [r["key"] for r in breach] == [f"calculation_cases:{b1['id']}"]
    assert report["counts"].get("MATCH") == 3 and report["isolation_breaches"] == 1
    assert "1 record(s) of another well were refused" in isw.summary_line(report)


def test_truncation_cancel_and_html_escaping(db):  # noqa: F811
    _world(db)
    report = isw.sweep(db, db.test_well_id, limit=2)
    assert report["truncated"] and report["checked"] == 2 and report["total"] == 3
    assert "TRUNCATED: 2 of 3 records checked" in isw.summary_line(report)
    stopped = isw.sweep(db, db.test_well_id, progress=lambda done, total: done < 1)
    assert stopped["cancelled"] and stopped["checked"] == 1
    report["rows"][0]["name"] = "<script>x</script>"
    page = isw.render_html(report, well_label="SYN <b>")
    assert "<script>" not in page and "&lt;script&gt;" in page and "SYN &lt;b&gt;" in page
    with pytest.raises(ValueError):
        isw.sweep(db, None)


# ---- M572/M573: every replayable service registered since M521 is in the catalogue and replays ---------------------
def test_m521_services_are_catalogued_unapproved_and_replay(db):  # noqa: F811
    from core import history_replay as hr

    ids = {e.method_id: e for e in mc.catalogue()}
    assert len(ids) == 69 and dict(mc.OWNER_APPROVALS) == {}          # M617 added m617.surge_swab_open_end
    assert all(e.approval == mc.NOT_APPROVED for e in ids.values())
    for module in (ex, dr):
        assert module.METHOD_ID in ids and hr.handles(module.METHOD_ID)
        assert ids[module.METHOD_ID].version == module.METHOD_VERSION
    case = ex.save_case(db, ex.evaluate(EXACT), well_id=db.test_well_id)
    entry = next(e for e in ch.load_history(db, well_id=db.test_well_id) if e.record_id == case["id"])
    assert ch.recalculate_entry(entry, db)["status"] == "MATCH"


# ---- M574: security re-checks for the dialogs added since M521 ----------------------------------------------------
def test_new_dialog_texts_are_plain_and_the_password_is_masked():
    from PySide6 import QtWidgets
    from PySide6.QtCore import Qt

    from dialogs.witsml_import_dialog import WitsmlImportDialog

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    d = WitsmlImportDialog(None, 1)
    try:
        assert d.password_edit.echoMode() == QtWidgets.QLineEdit.EchoMode.Password
        d.summary.setText("<b>x</b>")
        for label in (d.summary, d.status):
            label.setTextFormat(label.textFormat())
        src = inspect.getsource(WitsmlImportDialog)
        assert "setHtml" not in src and "RichText" not in src
        assert d.summary.textFormat() in (Qt.TextFormat.AutoText, Qt.TextFormat.PlainText)
    finally:
        d.deleteLater()
        app.processEvents()


def test_history_tab_button_runs_the_sweep_for_the_selected_well(db):  # noqa: F811
    from PySide6 import QtWidgets

    from tabs.calculation_history_tab import CalculationHistoryTab

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    other, a1, *_ = _world(db)
    tab = CalculationHistoryTab(db)
    try:
        assert not tab.sweep_btn.isEnabled()
        tab.set_well(db.test_well_id)
        assert tab.sweep_btn.isEnabled()
        tab.sweep_btn.click()
        app.processEvents()
        assert tab.last_sweep["well_id"] == db.test_well_id and tab.last_sweep["counts"] == {"MATCH": 3}
        assert "nothing written - MATCH 3" in tab.status.text()
        assert "Integrity sweep" in tab.detail.toPlainText()
        tab.set_well(other)
        assert tab.run_integrity_sweep()["checked"] == 1
    finally:
        tab.deleteLater()
        app.processEvents()
