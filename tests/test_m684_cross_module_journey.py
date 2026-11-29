"""M684: end-to-end SYNTHETIC journey across the M665-M683 work, in the real MainWindow (Linux offscreen Qt).

Well SYN-ALPHA: a calculation case is saved -> a W14 v2 program referencing it is reviewed and approved by two
other named users -> a 24 h time log with a negative duration is stored -> the W11 EOWR export lists the E-1
contradiction AND names the approved program in its provenance -> the Calc History tab re-checks EVERY record of the
well (coverage stated) and exports the sweep -> the stored rows are unchanged. Not Windows or desktop acceptance;
"Approved" is a DrillMaster workflow state, not a signature.
"""
from __future__ import annotations

import csv
from datetime import time

from test_m467_eowr_mainwindow_journey import _export  # noqa: F401
from test_m70_selection_audit import _pump, window  # noqa: F401  (module fixture reused)


def test_program_eowr_sweep_journey(window, monkeypatch, tmp_path):  # noqa: F811
    from core import hydraulics_hb_annulus_exact as ex
    from core import procedure_program as pp
    from core.database import TimeLog24H, User
    from tests.test_m571_integrity_sweep import EXACT

    win, db, ids = window
    well = ids["alpha"]
    people = {}
    with db.session_scope() as session:
        for name in ("author", "reviewer", "approver"):
            user = User(username=f"syn_m684_{name}", password_hash="x", full_name=f"SYN M684 {name.title()}",
                        role="supervisor", is_active=True)
            session.add(user)
            session.flush()
            people[name] = user.id
        log = TimeLog24H(report_id=ids["report_1"], time_from=time(6, 0), time_to=time(4, 0), duration=-2.0,
                         activity_description="SYN-M684 negative duration")
        session.add(log)
        session.flush()
        log_id = log.id
    try:
        case = ex.save_case(db, ex.evaluate(EXACT), well_id=well)
        content = pp.blank_content("SYN-M684 program", "tripping")
        content["steps"] = [pp.new_step("SYN trip out")]
        content["steps"][0]["references"] = [pp.reference_for_case(db, case["id"])]
        assert pp.readiness(db, well, content)["blocking"] == []

        def allow(_permission):
            return True

        row = pp.create_program(db, well, content, user_id=people["author"], has_permission=allow)
        key = row["program_key"]
        pp.transition(db, key, "submit", user_id=people["author"], has_permission=allow)
        row = pp.transition(db, key, "review", user_id=people["reviewer"], has_permission=allow)
        row = pp.transition(db, key, "approve", user_id=people["approver"], has_permission=allow,
                            confirmation=pp.approval_phrase(row))
        assert row["status"] == pp.APPROVED

        win.navigate_to({"type": "well", "id": well})
        _pump(0.4)
        text = _export(win, monkeypatch, tmp_path / "alpha-m684.html")
        assert f"time log {log_id} stores a negative duration -2 h" in text
        assert "Operational program &#x27;SYN-M684 program&#x27; r4 (Approved" in text
        assert "approved r4 (workflow state, not a signature)" in text

        history = win.calculation_history_tab
        win.tab_widget.setCurrentWidget(history)
        _pump(0.4)
        assert history.well_id == well
        history.sweep_btn.click()
        _pump(0.2)
        report = history.last_sweep
        assert report["well_id"] == well and report["checked"] == report["total"] >= 1
        assert "every record of the well was re-checked" in history.status.text()
        assert any(r["key"] == f"calculation_cases:{case['id']}" and r["status"] == "MATCH" for r in report["rows"])
        target = tmp_path / "alpha-sweep.csv"
        history.ask_sweep_path = lambda: str(target)
        history.sweep_export_btn.click()
        rows = list(csv.reader(target.open(encoding="utf-8")))
        assert rows[4][0] == "Coverage" and "every record of the well was re-checked" in rows[4][1]

        assert [r["action"] for r in pp.history(db, key)] == ["create", "submit", "review", "approve"]
        with db.session_scope() as session:
            assert session.get(TimeLog24H, log_id).duration == -2.0                    # reported, never repaired
    finally:
        with db.session_scope() as session:
            obj = session.get(TimeLog24H, log_id)
            if obj is not None:
                session.delete(obj)
