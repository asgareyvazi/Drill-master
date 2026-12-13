"""M566-M570: read-only WITSML 1.4.1.1 trajectory pilot against the SYNTHETIC loopback mock store (real HTTP).

Import safety: auth, timeout, retry, pagination, dedup, schema, units, wrong-well refusal, no secrets. All data are
SYNTHETIC (tools/witsml/mock_store.py); no real store, well or credential is used.
"""
from __future__ import annotations

import logging
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "witsml"))

from core import survey_revisions as sr  # noqa: E402
from core import witsml_pilot as wp  # noqa: E402
from mock_store import UIDS, MockStore, synthetic_stations  # noqa: E402
from tests.test_m73_contracts_history import db  # noqa: E402,F401

SECRET = "Syn-Secret-Pw-7731"
REF = wp.TrajectoryRef(**UIDS)


@pytest.fixture
def store(request):
    faults = getattr(request, "param", {}) or {}
    s = MockStore(password=SECRET, **faults)
    url = s.start()
    yield s, url
    s.stop()


def _spec(url, **kw):
    base = {"url": url, "username": "syn", "timeout_s": 5.0, "max_retries": 2, "backoff_s": (0.0,)}
    base.update(kw)
    return wp.ConnectionSpec(**base)


def _fetch(url, password=SECRET, **kw):
    sleeps = []
    p = wp.fetch(_spec(url, **kw), lambda: password, REF, well_id=7, sleep=sleeps.append)
    return p, sleeps


# ---- happy path, pagination, dedup ---------------------------------------------------------------------------------
def test_three_pages_are_merged_and_the_boundary_stations_kept_once(store):
    s, url = store
    p, _ = _fetch(url)
    expected = synthetic_stations()
    assert [r["md"] for r in p.rows] == [e["md"] for e in expected]
    assert [r["inc"] for r in p.rows] == [e["incl"] for e in expected]
    assert p.pages == 3 and p.duplicates_dropped == 2 and p.md_unit == "m" and p.retries == 0
    assert [r["md_min"] for r in s.requests] == [None, 270.0, 540.0]           # mdMn from the deepest station
    assert all(r["soap_action"] == wp.SOAP_ACTION and r["auth_ok"] for r in s.requests)
    assert p.header == {"nameWell": "SYN-WITSML-01", "nameWellbore": "SYN-WB-01", "name": "SYN-TRAJ-01",
                        "aziRef": "grid north"}
    assert len(p.payload_sha256) == 64


# ---- auth, retry, timeout ------------------------------------------------------------------------------------------
def test_wrong_password_is_an_auth_error_and_not_retried(store):
    s, url = store
    with pytest.raises(wp.WitsmlError) as err:
        _fetch(url, password="wrong")
    assert err.value.category == wp.AUTH and len(s.requests) == 1 and SECRET not in str(err.value)


@pytest.mark.parametrize("store", [{"fail_first": 2}], indirect=True)
def test_transient_503_is_retried_within_the_bound(store):
    s, url = store
    p, sleeps = _fetch(url)
    assert p.retries == 2 and len(sleeps) == 2 and len(p.rows) == 25


@pytest.mark.parametrize("store", [{"fail_first": 3}], indirect=True)
def test_retries_stop_at_the_bound(store):
    s, url = store
    with pytest.raises(wp.WitsmlError) as err:
        _fetch(url)
    assert err.value.category == wp.TRANSPORT and len(s.requests) == 3


@pytest.mark.parametrize("store", [{"delay_s": 1.5}], indirect=True)
def test_timeout_is_reported_and_retried(store):
    s, url = store
    with pytest.raises(wp.WitsmlError) as err:
        _fetch(url, timeout_s=0.3, max_retries=1)
    assert err.value.category == wp.TIMEOUT and len(s.requests) == 2


# ---- schema, server, pagination faults ----------------------------------------------------------------------------
@pytest.mark.parametrize("store,category,fragment", [
    ({"error_code": -425}, wp.SERVER, "-425"),
    ({"wrong_uid": True}, wp.WRONG_WELL, "SYN-W-OTHER"),
    ({"doctype": True}, wp.SCHEMA, "DOCTYPE"),
    ({"stall": True}, wp.PAGINATION, "no deeper station"),
    ({"mixed_units": True}, wp.UNITS, "mixed MD units"),
    ({"version": "1.3.1.1"}, wp.SCHEMA, "1.3.1.1"),
], indirect=["store"])
def test_unsafe_responses_are_refused(store, category, fragment):
    s, url = store
    with pytest.raises(wp.WitsmlError) as err:
        _fetch(url)
    assert err.value.category == category and fragment in str(err.value)


def test_units_conversion_and_refusal_without_a_server():
    xml = wp.mock_trajectory_xml(UIDS, [{"md": 0.0, "incl": 0.0, "azi": 0.0, "md_uom": "ft", "ang_uom": "rad"},
                                        {"md": 1000.0, "incl": math.pi / 6, "azi": math.pi / 2, "md_uom": "ft",
                                         "ang_uom": "rad"}])
    p = wp.fetch(_spec("https://store.invalid/x"), lambda: SECRET, REF, well_id=7,
                 transport=lambda body: wp.mock_soap_response(1, xml))
    assert p.md_unit == "ft" and p.rows[1]["inc"] == pytest.approx(30.0) and p.rows[1]["azi"] == pytest.approx(90.0)
    bad = wp.mock_trajectory_xml(UIDS, [{"md": 0.0, "incl": 0.0, "azi": 0.0, "md_uom": "km"}])
    with pytest.raises(wp.WitsmlError, match="UNITS"):
        wp.fetch(_spec("https://store.invalid/x"), lambda: SECRET, REF, well_id=7,
                 transport=lambda body: wp.mock_soap_response(1, bad))
    conflict = wp.mock_trajectory_xml(UIDS, [{"md": 10.0, "incl": 1.0, "azi": 2.0}, {"md": 10.0, "incl": 1.5,
                                                                                     "azi": 2.0}])
    with pytest.raises(wp.WitsmlError, match="twice with different angles"):
        wp.fetch(_spec("https://store.invalid/x"), lambda: SECRET, REF, well_id=7,
                 transport=lambda body: wp.mock_soap_response(1, conflict))


@pytest.mark.parametrize("url,fragment", [
    ("http://store.example/witsml", "https"), ("ftp://127.0.0.1/x", "https"),
    ("https://syn:pw" + chr(64) + "store.example/x", "credentials in the URL"), ("", "https"),
])
def test_unsafe_connection_settings_are_refused_before_any_request(url, fragment):
    calls = []
    with pytest.raises(wp.WitsmlError) as err:
        wp.fetch(_spec(url), lambda: SECRET, REF, well_id=7, transport=calls.append)
    assert err.value.category == wp.CONFIG and fragment in str(err.value) and calls == []


def test_uids_are_validated_and_escaped():
    with pytest.raises(wp.WitsmlError, match="uidWell"):
        wp.fetch(_spec("https://store.invalid/x"), lambda: SECRET, wp.TrajectoryRef('a"><x', "b", "c"), well_id=1,
                 transport=lambda body: b"")


# ---- import: review, wrong well, azimuth reference, no secrets -----------------------------------------------------
def test_import_requires_review_the_same_well_and_the_stated_reference(store, db, caplog):  # noqa: F811
    caplog.set_level(logging.DEBUG)
    s, url = store
    p = wp.fetch(_spec(url), lambda: SECRET, REF, well_id=db.test_well_id, sleep=lambda _x: None)
    kw = {"azimuth_reference": "grid", "depth_datum": "RKB"}
    with pytest.raises(wp.WitsmlError, match="REVIEW"):
        wp.import_preview(db, p, well_id=db.test_well_id, reviewed=False, **kw)
    with pytest.raises(wp.WitsmlError, match="WRONG_WELL"):
        wp.import_preview(db, p, well_id=db.test_well_id + 999, reviewed=True, **kw)
    with pytest.raises(wp.WitsmlError, match="no conversion"):
        wp.import_preview(db, p, well_id=db.test_well_id, reviewed=True, azimuth_reference="true",
                          depth_datum="RKB")
    assert sr.list_revisions(db, db.test_well_id) == []
    rev = wp.import_preview(db, p, well_id=db.test_well_id, reviewed=True, **kw)
    assert rev["source_type"] == "witsml" and rev["station_count"] == 25 and rev["azimuth_reference"] == "grid"
    assert rev["source_ref"].startswith("witsml://127.0.0.1|well=SYN-W-001|wellbore=SYN-WB-001|trajectory=SYN-T-001")
    assert p.payload_sha256 in rev["source_ref"]
    blob = repr(rev) + repr(p.__dict__) + caplog.text
    assert SECRET not in blob and "syn:" not in blob
    import sqlite3
    if getattr(db, "db_path", None):
        con = sqlite3.connect(db.db_path)
        dump = "\n".join(con.iterdump())
        con.close()
        assert SECRET not in dump


def test_preview_with_unknown_azimuth_reference_cannot_be_imported(db):  # noqa: F811
    xml = wp.mock_trajectory_xml(UIDS, [{"md": 0.0, "incl": 0.0, "azi": 0.0}, {"md": 30.0, "incl": 1.0, "azi": 5.0}],
                                 azi_ref="unknown")
    p = wp.fetch(_spec("https://store.invalid/x"), lambda: SECRET, REF, well_id=db.test_well_id,
                 transport=lambda body: wp.mock_soap_response(1, xml))
    assert any("must be true, grid or magnetic north" in w for w in p.warnings)
    with pytest.raises(wp.WitsmlError, match="is not true, grid or magnetic north"):
        wp.import_preview(db, p, well_id=db.test_well_id, reviewed=True, azimuth_reference="grid",
                          depth_datum="RKB")


def test_the_client_is_read_only():
    body = wp.soap_request(wp.build_query(REF)).decode()
    assert "WMLS_GetFromStore" in body
    src = Path(wp.__file__).read_text(encoding="utf-8")
    for verb in ("WMLS_AddToStore", "WMLS_UpdateInStore", "WMLS_DeleteFromStore"):
        assert verb not in body and f"<{verb}" not in src
    assert "not real-time" in wp.LABEL


def test_m688_byte_gate_refuses_doctype_before_any_parser_runs(monkeypatch):
    """M688 regression: after M658 added the expat pre-scan, nothing tested the byte-level DOCTYPE / ENTITY gate (mutant
    WP-doctype-allowed survived). The gate is defence in depth: it must refuse BEFORE any XML parser sees the bytes,
    including a declaration hidden in a comment that a parser would skip."""
    def parser_must_not_run(*_args, **_kwargs):
        raise AssertionError("an XML parser ran on a document the byte gate must refuse")

    monkeypatch.setattr(wp, "_prescan", parser_must_not_run)
    monkeypatch.setattr(wp.ET, "fromstring", parser_must_not_run)
    for body in (b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x "9">]><r>&x;</r>',
                 b"<r><!-- <!doctype hidden> --></r>",
                 "<r><!ENTITY  x 'y'></r>"):
        with pytest.raises(wp.WitsmlError) as err:
            wp._safe_xml(body, "the SOAP response")
        assert err.value.category == wp.SCHEMA and "DOCTYPE / ENTITY declaration" in str(err.value)
