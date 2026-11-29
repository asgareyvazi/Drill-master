"""M655-M664: WITSML pilot hardening against an ADVERSARIAL SYNTHETIC mock store (loopback, real HTTP).

Regressions for the defects reproduced in M658/M661 (old code accepted each case; see
docs/mission-reports/m601-m700-evidence/m663_witsml_adversarial.txt):
* a UTF-16 SOAP response with a DOCTYPE whose internal entity rewrote a station inclination (silently imported);
* a station in a foreign namespace was silently dropped (partial trajectory);
* unbounded element nesting;
* an inclination of 200 deg reached the preview;
* the same WITSML payload could be imported again and again (duplicate revisions).
Also: SSRF IP literals, no partial revision after a mid-read failure, and no password in any error, preview or DB.
The redirect / TLS cases are in test_m603. Stays a pilot; no real store is contacted.
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "witsml"))

from core import survey_revisions as sr  # noqa: E402
from core import witsml_pilot as wp  # noqa: E402
from mock_store import UIDS, MockStore  # noqa: E402
from tests.test_m73_contracts_history import db  # noqa: E402,F401

SECRET = "Syn-Hardening-Pw-4410"
REF = wp.TrajectoryRef(**UIDS)


def _spec(url, **kw):
    base = {"url": url, "username": "syn", "timeout_s": 5.0, "max_retries": 0, "backoff_s": (0.0,)}
    base.update(kw)
    return wp.ConnectionSpec(**base)


def _run(faults, page_size=10, well_id=7):
    store = MockStore(password=SECRET, page_size=page_size, **faults)
    url = store.start()
    try:
        return wp.fetch(_spec(url), lambda: SECRET, REF, well_id=well_id, sleep=lambda _x: None), store
    finally:
        store.stop()


@pytest.mark.parametrize("faults,page_size,category,fragment", [
    ({"utf16_entity": True}, 50, wp.SCHEMA, "DOCTYPE / ENTITY"),
    ({"utf16_entity": True}, 10, wp.SCHEMA, "DOCTYPE / ENTITY"),
    ({"foreign_station": True}, 10, wp.SCHEMA, "urn:syn-foreign"),
    ({"deep_nesting": 5000}, 10, wp.SCHEMA, "deeper than 64"),
    ({"deep_nesting": 70}, 10, wp.SCHEMA, "deeper than 64"),
    ({"bad_incl": 3}, 10, wp.INTEGRITY, "inclination 200"),
    ({"error_on_page": 2}, 10, wp.SERVER, "-999"),
])
def test_adversarial_store_responses_are_refused_without_leaking_the_password(faults, page_size, category, fragment):
    with pytest.raises(wp.WitsmlError) as err:
        _run(faults, page_size)
    assert err.value.category == category and fragment in str(err.value)
    assert SECRET not in str(err.value) and "syn:" not in str(err.value)


def test_moderate_nesting_below_the_bound_is_accepted():
    preview, _store = _run({"deep_nesting": 40})
    assert len(preview.rows) == 25


def test_utf16_document_without_doctype_still_parses():
    xml = wp.mock_trajectory_xml(UIDS, [{"md": 0.0, "incl": 0.0, "azi": 0.0}, {"md": 30.0, "incl": 1.0, "azi": 5.0}])
    raw = ('<?xml version="1.0" encoding="UTF-16"?>' + xml).encode("utf-16")
    assert [s["incl"] for s in wp.parse_trajectory(raw, REF)["stations"]] == [0.0, 1.0]


def test_data_element_without_namespace_is_refused():
    xml = wp.mock_trajectory_xml(UIDS, [{"md": 0.0, "incl": 0.0, "azi": 0.0}])
    bad = xml.replace("<md ", '<md xmlns="" ', 1)
    with pytest.raises(wp.WitsmlError, match="namespace 'none'"):
        wp.parse_trajectory(bad, REF)


def test_azimuth_outside_0_360_is_a_preview_warning():
    xml = wp.mock_trajectory_xml(UIDS, [{"md": 0.0, "incl": 0.0, "azi": 0.0}, {"md": 30.0, "incl": 2.0, "azi": 370.0}])
    preview = wp.fetch(_spec("https://store.example/witsml"), lambda: SECRET, REF, well_id=1,
                       transport=lambda _body: wp.mock_soap_response(1, xml), sleep=lambda _x: None)
    assert any("azimuth 370" in w for w in preview.warnings)


@pytest.mark.parametrize("url", ["https://169.254.169.254/store", "https://[fe80::1]/store", "https://0.0.0.0/store",
                                 "https://224.0.0.1/store", "https://240.0.0.1/store"])
def test_ssrf_ip_literals_are_refused(url):
    with pytest.raises(wp.WitsmlError, match="refused as a store URL"):
        wp.validate_spec(_spec(url))


@pytest.mark.parametrize("url", ["https://10.0.0.5/store", "https://store.example/witsml", "http://127.0.0.1:9/s",
                                 "http://[::1]:9/s"])
def test_ordinary_store_urls_still_pass(url):
    assert wp.validate_spec(_spec(url)) is None              # private (on-premises) and loopback stores stay usable
    preview = wp.fetch(_spec(url), lambda: SECRET, REF, well_id=1, sleep=lambda _x: None,
                       transport=lambda _body: wp.mock_soap_response(1, wp.mock_trajectory_xml(
                           UIDS, [{"md": 0.0, "incl": 0.0, "azi": 0.0}])))
    assert len(preview.rows) == 1


def test_a_failed_paged_read_writes_nothing(db):  # noqa: F811
    with pytest.raises(wp.WitsmlError, match="-999"):
        _run({"error_on_page": 3}, well_id=db.test_well_id)
    assert sr.list_revisions(db, db.test_well_id) == []


def test_a_replayed_import_is_refused_and_a_changed_payload_is_not(db):  # noqa: F811
    kw = {"azimuth_reference": "grid", "depth_datum": "RKB"}
    preview, _store = _run({}, well_id=db.test_well_id)
    first = wp.import_preview(db, preview, well_id=db.test_well_id, reviewed=True, **kw)
    again, _store = _run({}, well_id=db.test_well_id)
    assert again.payload_sha256 == preview.payload_sha256
    for candidate in (preview, again):
        with pytest.raises(wp.WitsmlError) as err:
            wp.import_preview(db, candidate, well_id=db.test_well_id, reviewed=True, mode="replace",
                              parent_id=first["id"], **kw)
        assert err.value.category == wp.REPLAY and f"revision {first['id']}" in str(err.value)
    assert len(sr.list_revisions(db, db.test_well_id)) == 1
    changed, _store = _run({}, page_size=7, well_id=db.test_well_id)         # other pages -> other payload bytes
    assert changed.payload_sha256 != preview.payload_sha256
    second = wp.import_preview(db, changed, well_id=db.test_well_id, reviewed=True, mode="replace",
                               parent_id=first["id"], **kw)
    assert second["mode"] == "replace" and len(sr.list_revisions(db, db.test_well_id)) == 2
    dump = ""
    if getattr(db, "db_path", None):
        con = sqlite3.connect(db.db_path)
        try:
            dump = "\n".join(con.iterdump())
        finally:
            con.close()
    assert SECRET not in dump + repr(preview.__dict__) + repr(second)


def test_ui_journey_adversarial_then_good_then_replay(db):  # noqa: F811
    from PySide6 import QtWidgets
    from PySide6.QtCore import QCoreApplication, QEvent

    from dialogs.witsml_import_dialog import WitsmlImportDialog

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    bad = MockStore(password=SECRET, foreign_station=True)
    good = MockStore(password=SECRET, page_size=8)
    bad_url, good_url = bad.start(), good.start()
    dialog = WitsmlImportDialog(db, db.test_well_id)
    try:
        for edit, value in ((dialog.user_edit, "syn"), (dialog.password_edit, SECRET),
                            (dialog.uid_well, UIDS["uid_well"]), (dialog.uid_wellbore, UIDS["uid_wellbore"]),
                            (dialog.uid_traj, UIDS["uid"])):
            edit.setText(value)
        dialog.timeout.setValue(5.0)
        dialog.retries.setValue(0)
        dialog.url_edit.setText(bad_url)
        assert dialog.preview() is None
        assert "Not previewed: SCHEMA" in dialog.status.text() and "urn:syn-foreign" in dialog.status.text()
        assert dialog.table.rowCount() == 0 and not dialog.import_btn.isEnabled()
        assert SECRET not in dialog.status.text() + dialog.summary.text()

        dialog.url_edit.setText(good_url)
        assert dialog.preview() is not None and dialog.table.rowCount() == 25
        dialog.reviewed.setChecked(True)
        dialog.azimuth.setCurrentIndex(dialog.azimuth.findData("grid"))
        dialog.datum.setText("RKB")
        assert dialog.do_import() is not None
        assert len(sr.list_revisions(db, db.test_well_id)) == 1

        assert dialog.preview() is not None                       # the same payload fetched again
        dialog.reviewed.setChecked(True)
        assert dialog.do_import() is None and "Not imported: REPLAY" in dialog.status.text()
        assert len(sr.list_revisions(db, db.test_well_id)) == 1
    finally:
        bad.stop()
        good.stop()
        dialog.reject()
        assert dialog.password_edit.text() == ""
        dialog.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()
