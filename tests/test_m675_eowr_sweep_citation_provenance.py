"""M675-M683: EOWR analyzer review fixes, integrity-sweep coverage + manual export (finding F-2), citation v2
audit, KA evidence quality and cross-module provenance. SYNTHETIC data only.

* E-1: a negative stored time-log duration hid an over-long day (R3 read 28 h + (-5 h) as CONSISTENT);
* E-2: a failed / absent daily-report or survey source read as INSUFFICIENT_DATA instead of NOT_ASSESSED;
* F-2: the sweep checked at most 500 records and said only "TRUNCATED"; it now pages through every record, states
  the coverage (records checked / not checked, per source) and exports it for manual review;
* C-1: a v2 citation marked NOT_VERIFIED that carries a document hash (``upgrade`` never writes one) is refused.
"""
from __future__ import annotations

import csv
import json
import sqlite3
from html import escape
from types import SimpleNamespace as NS

import pytest

from core import citation_passage as cp
from core import citation_record as cr
from core import citation_record_v2 as cr2
from core import eowr_consistency as ec
from core import hydraulics_hb_annulus_exact as ex
from core import integrity_sweep as isw
from core import knowledge_evidence_quality as keq
from core import procedure_program as pp
from core import report_provenance as rp
from tests.test_m571_integrity_sweep import EXACT, _dump, _second_well, _world
from tests.test_m73_contracts_history import db  # noqa: F401


def allow(_permission):
    return True


# ---- M675 EOWR analyzer review -------------------------------------------------------------------------------------
def _log(i, report_id, duration, **kw):
    return NS(id=i, report_id=report_id, duration=duration, time_from=kw.get("time_from"),
              time_to=kw.get("time_to"), is_npt=kw.get("is_npt", False))


def test_e1_a_negative_duration_is_a_contradiction_and_cannot_hide_a_long_day():
    data = {"time_logs_24h": [_log(1, 7, 28.0), _log(2, 7, -5.0)], "daily_reports": [], "summary": {"total_npt": 0.0}}
    result = next(r for r in ec.analyze(data)["results"] if r["rule"] == "time_log_day_total")
    assert result["status"] == ec.INCONSISTENT
    messages = [f["message"] for f in result["findings"]]
    assert any("negative duration -5 h" in m for m in messages)
    assert any("sum to 28 h (> 24 h)" in m for m in messages)          # the positive rows alone exceed 24 h


def test_e1_a_negative_row_alone_is_reported_even_when_the_day_fits():
    data = {"time_logs_24h": [_log(1, 7, 12.0), _log(2, 7, -1.0)], "daily_reports": []}
    result = next(r for r in ec.analyze(data)["results"] if r["rule"] == "time_log_day_total")
    assert result["status"] == ec.INCONSISTENT and len(result["findings"]) == 1
    ok = {"time_logs_24h": [_log(1, 7, 12.0), _log(2, 7, 12.0)], "daily_reports": []}
    assert ec.statuses(ec.analyze(ok))["time_log_day_total"] == ec.CONSISTENT


def test_e2_failed_daily_report_or_survey_sources_are_not_assessed():
    failed = ec.statuses(ec.analyze({"daily_reports": None, "surveys": None, "time_logs_24h": [], "summary": {}}))
    for rule in ("depth_continuity", "depth_within_day", "report_identity", "survey_within_depth"):
        assert failed[rule] == ec.NOT_ASSESSED, rule
    flagged = ec.statuses(ec.analyze({"daily_reports": [], "surveys": [],
                                      "source_query_status": {"daily_reports": "query-failed"}}))
    assert flagged["depth_continuity"] == ec.NOT_ASSESSED
    only_surveys = ec.statuses(ec.analyze({"daily_reports": [NS(id=1, depth_2400=100.0)], "surveys": None}))
    assert only_surveys["survey_within_depth"] == ec.NOT_ASSESSED
    empty = ec.statuses(ec.analyze({"daily_reports": [], "surveys": []}))
    assert empty["depth_continuity"] == ec.INSUFFICIENT_DATA      # present but empty stays INSUFFICIENT_DATA


# ---- M676-M678 integrity sweep coverage (F-2) ----------------------------------------------------------------------
def _cases(db, n, well_id=None):  # noqa: F811
    for i in range(n):
        ex.save_case(db, ex.evaluate({**EXACT, "flow_rate_gpm": 40.0 + i}), well_id=well_id or db.test_well_id)


def test_a_page_states_which_records_were_not_checked(db):  # noqa: F811
    _cases(db, 5)
    page = isw.sweep(db, db.test_well_id, limit=2, offset=1)
    assert (page["checked"], page["total"], page["unchecked_newer"], page["unchecked_older"]) == (2, 5, 1, 2)
    text = isw.coverage_statement(page)
    assert text.startswith("COVERAGE: records 2-3 of 5 (newest first) re-checked")
    assert "1 NEWER record(s) NOT CHECKED" in text and "2 OLDER record(s) NOT CHECKED" in text
    assert page["coverage"] == [{"source": "Calculation case", "total": 5, "checked": 2}]
    whole = isw.sweep(db, db.test_well_id)
    assert isw.coverage_statement(whole).endswith("every record of the well was re-checked.")
    with pytest.raises(ValueError):
        isw.sweep(db, db.test_well_id, offset=-1)
    with pytest.raises(ValueError):
        isw.sweep(db, db.test_well_id, limit=0)


def test_sweep_all_pages_through_every_record_and_writes_nothing(db):  # noqa: F811
    other, *_ = _world(db)
    _cases(db, 4)
    before = _dump(db)
    report = isw.sweep_all(db, db.test_well_id, page=2)
    assert report["checked"] == report["total"] == 7 and not report["truncated"]
    assert report["unchecked_older"] == 0 and report["changed_during_sweep"] is False
    keys = [r["key"] for r in report["rows"]]
    assert len(keys) == len(set(keys)) == 7                       # pages neither overlap nor skip
    assert keys == [r["key"] for r in isw.sweep(db, db.test_well_id)["rows"]]
    assert report["rows_sha256"] == isw.sweep(db, db.test_well_id)["rows_sha256"]
    assert {c["source"]: (c["total"], c["checked"]) for c in report["coverage"]} == {
        "Calculation case": (6, 6), "Survey revision": (1, 1)}
    assert _dump(db) == before
    assert isw.sweep_all(db, other, page=1)["checked"] == 1


def test_sweep_all_reports_cap_cancel_and_a_history_that_changed(db, monkeypatch):  # noqa: F811
    _cases(db, 3)
    capped = isw.sweep_all(db, db.test_well_id, page=1, max_records=2)
    assert capped["checked"] == 2 and capped["unchecked_older"] == 1 and capped["truncated"]
    assert "1 OLDER record(s) NOT CHECKED" in isw.coverage_statement(capped)
    stopped = isw.sweep_all(db, db.test_well_id, page=1, progress=lambda done, total: done < 2)
    assert stopped["cancelled"] and stopped["checked"] == 2
    assert "CANCELLED" in isw.coverage_statement(stopped)
    from core import calculation_history as ch

    real = ch.count_history
    calls = {"n": 0}

    def growing(db_, **kw):
        calls["n"] += 1
        return real(db_, **kw) + (1 if calls["n"] > 1 and not kw.get("sources") else 0)

    monkeypatch.setattr(ch, "count_history", growing)
    moved = isw.sweep_all(db, db.test_well_id, page=2)
    assert moved["changed_during_sweep"] is True
    assert "CHANGED_DURING_SWEEP" in isw.coverage_statement(moved)


def test_manual_export_puts_the_coverage_first_and_escapes_html(db, tmp_path):  # noqa: F811
    _world(db)
    report = isw.sweep(db, db.test_well_id, limit=2)
    path = tmp_path / "sweep.csv"
    assert isw.export_csv(report, str(path), well_label="SYN-C-01") == 2
    rows = list(csv.reader(path.open(encoding="utf-8")))
    assert rows[4][0] == "Coverage" and rows[4][1].startswith("COVERAGE: records 1-2 of 3")
    assert "1 OLDER record(s) NOT CHECKED" in rows[4][1]
    assert ["Source", "Records of the well", "Re-checked"] in rows
    assert any(r[:2] == ["Survey revision", "1"] for r in rows)
    assert rows[-1][5] in ("MATCH", "VERIFIED")
    report["rows"][0]["name"] = "<script>x</script>"
    html_path = tmp_path / "sweep.html"
    isw.export_html(report, str(html_path))
    text = html_path.read_text(encoding="utf-8")
    assert "<script>x" not in text and escape("<script>x</script>") in text
    assert escape(isw.coverage_statement(report)) in text


def test_history_tab_sweeps_everything_and_exports_only_the_current_well(db, tmp_path):  # noqa: F811
    from PySide6 import QtWidgets

    from tabs.calculation_history_tab import CalculationHistoryTab

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    other, *_ = _world(db)
    tab = CalculationHistoryTab(db)
    target = tmp_path / "out.csv"
    tab.ask_sweep_path = lambda: str(target)
    try:
        tab.set_well(db.test_well_id)
        assert not tab.sweep_export_btn.isEnabled() and tab.export_integrity_sweep() is None
        tab.sweep_btn.click()
        app.processEvents()
        assert "every record of the well was re-checked" in tab.status.text()
        assert tab.sweep_export_btn.isEnabled()
        tab.sweep_export_btn.click()
        app.processEvents()
        assert target.exists() and "Integrity sweep written" in tab.status.text()
        tab.set_well(other)
        assert tab.last_sweep is None and not tab.sweep_export_btn.isEnabled()
        tab.ask_sweep_path = lambda: ""
        tab.run_integrity_sweep()
        assert tab.export_integrity_sweep() is None                 # cancelled file dialog writes nothing
    finally:
        tab.deleteLater()
        app.processEvents()


# ---- M679 citation v2 audit ----------------------------------------------------------------------------------------
def _v2_entry(**over):
    quote = "SYN quote"
    entry = {"label": "S1", "document_id": 1, "page_id": 1, "page_no": 1, "start": 0, "end": 9, "quote": quote,
             "text_version": "a" * 64, "file_name": "syn.pdf", "document_sha256": None,
             "page_text_sha256": "a" * 64, "quote_sha256": cr2.sha256_text(quote), "offset_unit": cr2.OFFSET_UNIT,
             "verification_state": cr2.NOT_VERIFIED}
    entry.update(over)
    entry["passage_id"] = cr2.passage_id(entry["document_sha256"], entry["page_no"], entry["start"], entry["end"],
                                         entry["quote_sha256"])
    return entry


def test_c1_an_unverified_entry_with_a_document_hash_is_refused(db):  # noqa: F811
    assert cr2.integrity_problem(_v2_entry()) == ""
    forged = _v2_entry(document_sha256="b" * 64)                   # passage_id recomputed: only C-1 catches it
    assert "NOT_VERIFIED with a document content hash" in cr2.integrity_problem(forged)
    assert cr2.integrity_problem(_v2_entry(document_sha256="b" * 64, verification_state=cr2.VERIFIED_EXACT)) == ""
    record = {"record_version": cr2.RECORD_VERSION, "citations": [forged]}
    result = cp.verify(db, record)[0]
    assert result["status"] == cr.UNREADABLE and "NOT_VERIFIED" in result["reason"]


def test_the_assistant_still_writes_v1_records():
    import inspect

    from tabs import knowledge_assistant as kat

    source = inspect.getsource(kat)
    assert "cr.build_record(" in source and "citation_record_v2" not in source
    assert cr.RECORD_VERSION == "M320-E citation record v1"


# ---- M680 KA evidence quality --------------------------------------------------------------------------------------
def _ev(label, doc, *, method="pdf-text", status="approved", coverage=0.9, page_id=1, start=0, end=10, flag=False):
    return NS(label=label, document_id=doc, method=method, review_status=status, coverage=coverage,
              instruction_like=flag, page_instruction_like=False, page_id=page_id, start=start, end=end)


def test_evidence_quality_levels_are_explicit_and_never_claim_correctness():
    none = keq.assess(NS(evidence=[], retrieval=None))
    assert none["level"] == keq.NO_EVIDENCE and none["answer_flags"] == ["NO_EVIDENCE"]
    clean = keq.assess(NS(evidence=[_ev("S1", 1), _ev("S2", 2, page_id=2)], retrieval=NS(conflicts=[])))
    assert clean["level"] == keq.NO_FLAG_RAISED and clean["documents"] == 2
    assert "do not verify the answer" in keq.summary_text(clean)
    single = keq.assess(NS(evidence=[_ev("S1", 1), _ev("S2", 1, start=20, end=30)], retrieval=None))
    assert single["level"] == keq.WEAK and single["answer_flags"] == ["SINGLE_DOCUMENT"]
    ocr = keq.assess(NS(evidence=[_ev("S1", 1, method="ocr", status="extracted"),
                                  _ev("S2", 2, method="ocr", status="edited", coverage=0.2)], retrieval=None))
    assert ocr["answer_flags"] == ["ALL_OCR", "NONE_REVIEWED"] and ocr["level"] == keq.WEAK
    assert ocr["passages"][0]["flags"] == ["OCR_TEXT", "UNREVIEWED_EXTRACT"]
    assert ocr["passages"][1]["flags"] == ["OCR_TEXT", "EDITED_TEXT", "PARTIAL_TERM_MATCH"]


def test_a_conflict_marks_the_passages_on_each_side():
    conflict = NS(quantity="mud weight", unit="ppg", values=[(10.0, "p1:0-10"), (12.0, "p2:0-10")])
    quality = keq.assess(NS(evidence=[_ev("S1", 1), _ev("S2", 2, page_id=2), _ev("S3", 3, page_id=3)],
                            retrieval=NS(conflicts=[conflict])))
    assert quality["answer_flags"] == ["CONFLICTS"] and quality["level"] == keq.MIXED
    assert [p["flags"] for p in quality["passages"]] == [["IN_CONFLICT"], ["IN_CONFLICT"], []]
    all_flagged = keq.assess(NS(evidence=[_ev("S1", 1, coverage=0.1), _ev("S2", 2, page_id=2, flag=True)],
                                retrieval=None))
    assert all_flagged["answer_flags"] == [] and all_flagged["level"] == keq.WEAK   # no passage is unflagged
    one_flag = keq.assess(NS(evidence=[_ev("S1", 1, flag=True), _ev("S2", 2, page_id=2)], retrieval=None))
    assert one_flag["level"] == keq.MIXED and "S1: instruction-like text" in keq.summary_text(one_flag)


def test_the_diagnostics_show_the_evidence_quality_escaped():
    from tabs.knowledge_assistant import render_diagnostics_html

    answer = NS(state="ready", mode="extractive", draft="", retrieval=None, check=None, model_state="",
                evidence=[_ev("S<1>", 1, method="ocr")], text="")
    html = render_diagnostics_html(answer)
    assert "<b>Evidence quality</b>" in html and "S&lt;1&gt;: OCR text" in html and "S<1>" not in html


# ---- M681 cross-module provenance ----------------------------------------------------------------------------------
@pytest.fixture
def people(db):  # noqa: F811
    from core.database import User

    ids = {}
    with db.session_scope() as session:
        for name in ("author", "reviewer", "approver"):
            user = User(username=f"syn_p_{name}", password_hash="x", full_name=f"SYN {name.title()}", is_active=True)
            session.add(user)
            session.flush()
            ids[name] = user.id
    return ids


def _approved_program(db, people, title="SYN provenance program"):  # noqa: F811
    content = pp.blank_content(title, "tripping")
    content["steps"] = [pp.new_step("SYN step")]
    row = pp.create_program(db, db.test_well_id, content, user_id=people["author"], has_permission=allow)
    key = row["program_key"]
    pp.transition(db, key, "submit", user_id=people["author"], has_permission=allow)
    row = pp.transition(db, key, "review", user_id=people["reviewer"], has_permission=allow)
    pp.transition(db, key, "approve", user_id=people["approver"], has_permission=allow,
                  confirmation=pp.approval_phrase(row))
    return key, content


def test_plan_and_eowr_provenance_name_the_operational_programs(db, people):  # noqa: F811
    for kind in ("plan", "eowr"):
        assert "Operational program (W14 v2): none recorded" in rp.build(db, kind, db.test_well_id)["revisions"]
    assert not any("Operational program" in r for r in rp.build(db, "npt", db.test_well_id)["revisions"])
    key, content = _approved_program(db, people)
    line = next(r for r in rp.build(db, "eowr", db.test_well_id)["revisions"] if "SYN provenance program" in r)
    assert "r4 (Approved, SHA-256 " in line and "approved r4 (workflow state, not a signature)" in line
    content["steps"].append(pp.new_step("SYN later step"))
    pp.revise(db, key, content, user_id=people["author"], has_permission=allow)
    line = next(r for r in rp.build(db, "plan", db.test_well_id)["revisions"] if "SYN provenance program" in r)
    assert "r5 (Draft" in line and "approved r4 SUPERSEDED by later content" in line
    other = _second_well(db)
    assert "Operational program (W14 v2): none recorded" in rp.build(db, "eowr", other)["revisions"]


def test_provenance_text_is_escaped_in_the_report_block(db, people):  # noqa: F811
    _approved_program(db, people, title="SYN <i>tag</i>")
    block = rp.block_html(rp.build(db, "eowr", db.test_well_id))
    assert "<i>tag</i>" not in block and escape("SYN <i>tag</i>") in block


def test_nothing_in_these_paths_writes_to_the_database(db, people):  # noqa: F811
    _approved_program(db, people)
    con = sqlite3.connect(db.db_path)
    before = con.execute("select count(*) from procedure_program_revisions").fetchone()[0]
    con.close()
    rp.build(db, "eowr", db.test_well_id)
    isw.sweep_all(db, db.test_well_id)
    con = sqlite3.connect(db.db_path)
    assert con.execute("select count(*) from procedure_program_revisions").fetchone()[0] == before
    con.close()
    assert json.loads(json.dumps(keq.assess(NS(evidence=[], retrieval=None))))["level"] == keq.NO_EVIDENCE
