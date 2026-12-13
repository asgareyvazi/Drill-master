"""Phase 16: stale-calculation detection in operational programs — successor proposal, explicit replacement,
workspace signal, and the real Procedures dialog. SYNTHETIC well, users and calculation cases only.

Oracle: every expected case id is the id of a case the test itself created, chosen by the written rule (the newest
CURRENT case derived from, or of the same calculator as, the referenced case); nothing is read back from the code
under test to build an expectation.
"""
from __future__ import annotations

from datetime import date

import pytest

from core import calculation_cases as cc
from core import mud_engineering as me
from core import procedure_program as pp
from core import survey_revisions as sr
from core import well_workspace as ww
from core.database import CalculationCase, CalculationSourceLink, DailyReport, MudReport, Well
from test_m70_selection_audit import _pump, window  # noqa: F401  (module fixture reused)
from tests.test_m665_w14_program import _blank, allow, people  # noqa: F401
from tests.test_m73_contracts_history import db  # noqa: F401

ROWS = [{"md": 0.0, "inc": 0.0, "azi": 0.0}, {"md": 300.0, "inc": 3.0, "azi": 40.0}]


def _case(db, wid, name, calculator="Hydraulics", parent_id=None, survey=None):  # noqa: F811
    inputs = {"q": name}
    if survey is not None:
        inputs["extra:survey"] = {"label": "survey", "value": {"revision_id": survey}}
    return cc.save_case(db, calculator=calculator, name=name, inputs=inputs, results={"p": name},
                        method="w13.hydraulics.circulating_system", method_version="1", well_id=wid,
                        parent_id=parent_id)


def test_a_current_reference_has_no_proposal(db):  # noqa: F811
    wid = db.test_well_id
    ref = pp.reference_for_case(db, _case(db, wid, "SYN a")["id"])
    assert pp.evaluate_reference(db, wid, ref)["state"] == pp.CURRENT
    assert pp.suggested_replacement(db, wid, ref) is None


def test_w14_reports_unassessed_source_freshness_without_blocking_reference(db):  # noqa: F811
    from core import source_freshness as sf

    wid = db.test_well_id
    case = _case(db, wid, "SYN typed-input case")
    ref = pp.reference_for_case(db, case["id"])
    evaluated = pp.evaluate_reference(db, wid, ref)
    assert evaluated["state"] == pp.CURRENT
    assert evaluated["source_freshness"] == sf.NOT_LINKED
    content = _blank("SYN unassessed source program")
    content["steps"][0]["calc_refs"] = [ref]
    readiness = pp.readiness(db, wid, content)
    assert not any(f"case {case['id']}" in item for item in readiness["blocking"])
    assert any(f"case {case['id']}" in item and "NOT LINKED / not assessed" in item
               for item in readiness["warnings"])


def test_w14_blocks_a_case_with_a_foreign_structured_lineage_source(db):  # noqa: F811
    from core import record_identity

    wid = db.test_well_id
    with db.session_scope() as session:
        original_well = session.get(Well, wid)
        foreign = Well(name="SYN-C-02", code="SYN-C-02", project_id=original_well.project_id)
        session.add(foreign)
        session.flush()
        foreign_well_id = foreign.id
    source = _case(db, foreign_well_id, "SYN foreign source")
    target = _case(db, wid, "SYN target with foreign source")
    with db.session_scope() as session:
        source_row = session.get(CalculationCase, source["id"])
        session.add(CalculationSourceLink(
            case_id=target["id"], link_type="recalculation_of", source_table="calculation_cases",
            source_id=source["id"], source_well_id=foreign_well_id, source_wellbore_id=None,
            source_method=source_row.method, source_method_version=source_row.method_version,
            recalc_method="syn.method", recalc_method_version="v1", verification_status="SYNTHETIC",
            method_changed=False, source_fingerprint=record_identity.fingerprint("calculation_cases", source_row),
        ))
    ref = pp.reference_for_case(db, target["id"])
    state = pp.evaluate_reference(db, wid, ref)
    assert state["state"] == pp.STALE
    assert any("Foreign-well sources are not treated as current" in reason for reason in state["reasons"])
    content = _blank("SYN foreign-source program")
    content["steps"][0]["calc_refs"] = [ref]
    readiness = pp.readiness(db, wid, content)
    assert any("is STALE" in issue and "Foreign-well sources" in issue for issue in readiness["blocking"])


def test_newer_case_of_the_same_calculator_is_proposed(db):  # noqa: F811
    wid = db.test_well_id
    old = _case(db, wid, "SYN old")
    _case(db, wid, "SYN other calculator", calculator="Quick Calc")          # unrelated: never proposed
    newer = _case(db, wid, "SYN newer")
    got = pp.suggested_replacement(db, wid, pp.reference_for_case(db, old["id"]))
    assert got is not None and got["reference"]["case_id"] == newer["id"]
    assert got["reference"]["results_sha256"] == pp.results_sha256({"p": "SYN newer"})
    assert got["label"] == "SCREENING"


def test_a_derived_case_of_another_calculator_is_followed_through_the_lineage(db):  # noqa: F811
    wid = db.test_well_id
    root = _case(db, wid, "SYN root")
    child = _case(db, wid, "SYN child", calculator="Hydraulics (rerun)", parent_id=root["id"])
    grandchild = _case(db, wid, "SYN grandchild", calculator="Hydraulics (rerun 2)", parent_id=child["id"])
    got = pp.suggested_replacement(db, wid, pp.reference_for_case(db, root["id"]))
    assert got["reference"]["case_id"] == grandchild["id"]


def test_no_proposal_when_the_source_changed_and_nothing_was_rerun(db):  # noqa: F811
    wid = db.test_well_id
    first = sr.save_revision(db, wid, ROWS, azimuth_reference="grid", depth_datum="RKB")
    old = _case(db, wid, "SYN on rev 1", survey=first["id"])
    second = sr.save_revision(db, wid, ROWS + [{"md": 600.0, "inc": 6.0, "azi": 41.0}], mode="replace",
                              parent_id=first["id"], azimuth_reference="grid", depth_datum="RKB")
    ref = pp.reference_for_case(db, old["id"])
    assert pp.evaluate_reference(db, wid, ref)["state"] == pp.STALE
    assert pp.suggested_replacement(db, wid, ref) is None
    # a newer case that still used the old revision is itself STALE: not proposed either
    _case(db, wid, "SYN still on rev 1", survey=first["id"])
    assert pp.suggested_replacement(db, wid, ref) is None
    rerun = _case(db, wid, "SYN on rev 2", survey=second["id"])
    assert pp.suggested_replacement(db, wid, ref)["reference"]["case_id"] == rerun["id"]


def test_replace_reference_is_pure_deduplicates_and_refuses_unknown_targets(db):  # noqa: F811
    wid = db.test_well_id
    a, b = _case(db, wid, "SYN a"), _case(db, wid, "SYN b")
    content = _blank()
    content["steps"][0]["calc_refs"] = [pp.reference_for_case(db, a["id"])]
    new_ref = pp.reference_for_case(db, b["id"])
    out = pp.replace_reference(content, 1, a["id"], new_ref)
    assert [r["case_id"] for r in out["steps"][0]["calc_refs"]] == [b["id"]]
    assert [r["case_id"] for r in content["steps"][0]["calc_refs"]] == [a["id"]]      # input untouched
    both = _blank()
    both["steps"][0]["calc_refs"] = [pp.reference_for_case(db, a["id"]), new_ref]
    assert [r["case_id"] for r in pp.replace_reference(both, 1, a["id"], new_ref)["steps"][0]["calc_refs"]] == [
        b["id"]]
    with pytest.raises(pp.ProgramError, match="step 3 does not exist"):
        pp.replace_reference(content, 3, a["id"], new_ref)
    with pytest.raises(pp.ProgramError, match=f"does not reference calculation case {b['id']}"):
        pp.replace_reference(content, 1, b["id"], new_ref)


def test_workspace_flags_an_approved_program_whose_reference_went_stale(db, people):  # noqa: F811
    wid = db.test_well_id
    area = {a.key: a for a in ww.overview(db, wid)}["programs"]
    assert (area.state, area.summary) == (ww.EMPTY, "No revisioned program for this well.")
    case = _case(db, wid, "SYN hyd")
    content = _blank("SYN trip program")
    content["steps"][0]["calc_refs"] = [pp.reference_for_case(db, case["id"])]
    row = pp.create_program(db, wid, content, user_id=people["author"], has_permission=allow)
    key = row["program_key"]
    pp.transition(db, key, "submit", user_id=people["author"], has_permission=allow)
    row = pp.transition(db, key, "review", user_id=people["reviewer"], has_permission=allow)
    pp.transition(db, key, "approve", user_id=people["approver"], has_permission=allow,
                  confirmation=pp.approval_phrase(row))
    area = {a.key: a for a in ww.overview(db, wid)}["programs"]
    assert area.state == ww.OK
    assert area.summary == ("1 program(s) (Approved: 1); no known blocking calculation-reference finding "
                            "(unassessed sources remain warnings)")
    _case(db, wid, "SYN hyd 2")
    area = {a.key: a for a in ww.overview(db, wid)}["programs"]
    assert area.state == ww.ATTENTION and area.target == "procedure_widget"
    assert area.summary == ("1 program(s) (Approved: 1); 1 rely on a calculation that is not current — "
                            "'SYN trip program' r4 Approved: STALE")


def test_mud_ddr_source_change_stales_a_program_and_workspace(db, people):  # noqa: F811
    wid = db.test_well_id
    with db.session_scope() as session:
        report = DailyReport(well_id=wid, report_date=date(2026, 4, 1), report_number=1)
        session.add(report)
        session.flush()
        mud = MudReport(well_id=wid, report_id=report.id, report_date=date(2026, 4, 1),
                        mw=75.0, pv=20.0, yp=10.0)
        session.add(mud)
        session.flush()
        mud_id = mud.id
    sample = me.load_sample(db, mud_id)
    case = me.save_evaluation(db, sample, well_id=wid)
    content = _blank("SYN mud-linked program")
    content["steps"][0]["calc_refs"] = [pp.reference_for_case(db, case["id"])]
    program = pp.create_program(db, wid, content, user_id=people["author"], has_permission=allow)
    assert pp.readiness(db, wid, program["content"])["blocking"] == []
    assert {a.key: a for a in ww.overview(db, wid)}["programs"].state == ww.OK

    with db.session_scope() as session:
        session.get(MudReport, mud_id).pv = 22.0
    ref_state = pp.evaluate_reference(db, wid, pp.reference_for_case(db, case["id"]))
    assert ref_state["state"] == pp.STALE and any("pv 20.0 → 22.0" in reason for reason in ref_state["reasons"])
    readiness = pp.readiness(db, wid, program["content"])
    assert any("is STALE" in problem and "DDR SOURCE CHANGED" in problem for problem in readiness["blocking"])
    with pytest.raises(pp.ProgramError, match="cannot submit: step 1: calculation case .* is STALE"):
        pp.transition(db, program["program_key"], "submit", user_id=people["author"], has_permission=allow)
    assert {a.key: a for a in ww.overview(db, wid)}["programs"].state == ww.ATTENTION


def test_procedures_dialog_shows_why_and_updates_a_stale_reference(window):  # noqa: F811
    """Real MainWindow: a linked case is superseded -> the step cell is amber with the reason, submit is refused ->
    "Update stale references..." (confirmed) -> CURRENT -> save -> submit accepted; the workspace follows."""
    from core.database import CalculationCase
    from dialogs.procedure_program_dialog import BLOCKING_REF_BRUSH, ProcedureProgramDialog

    win, db, ids = window  # noqa: F811  (the main-window database, not the db fixture)
    well = ids["alpha"]
    old = cc.save_case(db, calculator="SYN P16 calc", name="SYN P16 first", inputs={"a": 1}, results={"r": 1},
                       well_id=well)
    dialog = None
    try:
        win.navigate_to({"type": "well", "id": well})
        _pump(0.3)
        win.tab_widget.setCurrentWidget(win.procedure_widget)
        _pump(0.3)
        win.procedure_widget.program_btn.click()
        _pump(0.2)
        dialog = win.procedure_widget.findChild(ProcedureProgramDialog, "procedureProgramDialog")
        assert dialog is not None and dialog.well_id == well
        dialog.new_btn.click()                                      # blank program with one step
        dialog.table.setCurrentCell(0, 1)
        dialog.case_combo.setCurrentIndex(dialog.case_combo.findData(old["id"]))
        dialog.add_ref_btn.click()
        dialog.save_btn.click()
        assert dialog.head["revision"] == 1
        dialog.update_refs_btn.click()
        assert dialog.status.text() == "No stale calculation reference in this program."

        newer = cc.save_case(db, calculator="SYN P16 calc", name="SYN P16 second", inputs={"a": 2},
                             results={"r": 2}, well_id=well)
        dialog.open_program(dialog.head["program_key"])
        cell = dialog.table.item(0, 6)
        assert cell.text() == f"#{old['id']} STALE"
        assert f"a newer 'SYN P16 calc' case {newer['id']} exists for this well" in cell.toolTip()
        assert cell.background().color() == BLOCKING_REF_BRUSH
        assert "BLOCKING: step 1" in dialog.warnings.toPlainText()
        win.tab_widget.setCurrentWidget(win.well_info_tab)
        _pump(0.2)
        panel = win.well_info_tab.workspace_panel
        panel.refresh_btn.click()
        programs = [a.key for a in panel.areas].index("programs")
        assert panel.table.item(programs, 1).text() == "ATTENTION"

        dialog.ask_confirm = lambda _title, _text: False             # declined: nothing changes
        assert dialog.update_stale_references() == 0
        assert dialog.status.text() == "No reference changed." and "STALE" in dialog.table.item(0, 6).text()
        asked = []
        dialog.ask_confirm = lambda title, text: asked.append(text) or True
        dialog.update_refs_btn.click()
        assert asked == [f"Replace these references?\nstep 1: case {old['id']} -> case {newer['id']} (SYN P16 calc)"]
        assert dialog.table.item(0, 6).text() == f"#{newer['id']} CURRENT"
        assert dialog.status.text() == "1 reference(s) updated - save a revision to keep them."
        assert pp.latest(db, dialog.head["program_key"])["content"]["steps"][0]["calc_refs"][0]["case_id"] == old["id"]
        dialog.save_btn.click()
        assert dialog.head["revision"] == 2
        assert dialog.head["content"]["steps"][0]["calc_refs"][0]["case_id"] == newer["id"]
        dialog.submit_btn.click()
        assert dialog.head["status"] == pp.IN_REVIEW
        assert not dialog.update_refs_btn.isEnabled()                # not editable while in review
        with db.session_scope() as session:                          # the old case itself is never altered
            assert session.get(CalculationCase, old["id"]).results == {"r": 1}
        panel.refresh_btn.click()
        assert panel.table.item(programs, 1).text() == "OK"
    finally:
        if dialog is not None:
            dialog.close()
            _pump(0.1)


def _scoped_case(db, wid, name, section, *, depth_from=1000.0, depth_to=2000.0, wellbore_id=None,  # noqa: F811
                 method="w13.hydraulics.circulating_system", method_version="1", parent_id=None):
    inputs = {"section": {"label": "Section", "value": section},
              "depth_from": {"label": "Depth from", "value": depth_from, "unit": "m"},
              "depth_to": {"label": "Depth to", "value": depth_to, "unit": "m"}, "flow": name}
    return cc.save_case(db, calculator="Hydraulics", name=name, inputs=inputs, results={"p": name},
                        method=method, method_version=method_version, well_id=wid, wellbore_id=wellbore_id,
                        parent_id=parent_id)


def test_newer_case_in_a_different_section_is_not_a_stale_successor(db):  # noqa: F811
    wid = db.test_well_id
    old = _scoped_case(db, wid, "SYN 8-1/2 run", "8-1/2 in")
    _scoped_case(db, wid, "SYN 6-1/8 run", "6-1/8 in")
    ref = pp.reference_for_case(db, old["id"])
    assert pp.evaluate_reference(db, wid, ref)["state"] == pp.CURRENT
    assert pp.suggested_replacement(db, wid, ref) is None


def test_same_scope_newer_calculator_version_needs_review_but_is_not_auto_proposed(db):  # noqa: F811
    wid = db.test_well_id
    old = _scoped_case(db, wid, "SYN version 1", "8-1/2 in", method_version="1")
    _scoped_case(db, wid, "SYN version 2", "8-1/2 in", method_version="2")
    ref = pp.reference_for_case(db, old["id"])
    assert pp.evaluate_reference(db, wid, ref)["state"] == pp.STALE
    assert pp.suggested_replacement(db, wid, ref) is None


def test_replacement_does_not_cross_wellbore(db):  # noqa: F811
    from core.database import Wellbore

    wid = db.test_well_id
    with db.session_scope() as session:
        original = Wellbore(well_id=wid, name="SYN original", wellbore_type="original")
        sidetrack = Wellbore(well_id=wid, name="SYN sidetrack", wellbore_type="sidetrack")
        session.add_all([original, sidetrack])
        session.flush()
        original_id, sidetrack_id = original.id, sidetrack.id
    old = _scoped_case(db, wid, "SYN original run", "8-1/2 in", wellbore_id=original_id)
    _scoped_case(db, wid, "SYN sidetrack run", "8-1/2 in", wellbore_id=sidetrack_id)
    ref = pp.reference_for_case(db, old["id"])
    assert pp.evaluate_reference(db, wid, ref)["state"] == pp.CURRENT
    assert pp.suggested_replacement(db, wid, ref) is None


def test_lineaged_method_change_is_proposed_only_with_an_explicit_confirmation_detail(db):  # noqa: F811
    wid = db.test_well_id
    old = _scoped_case(db, wid, "SYN method 1", "8-1/2 in", method="syn.method.one", method_version="1")
    rerun = _scoped_case(db, wid, "SYN method 2", "8-1/2 in", method="syn.method.two", method_version="2",
                         parent_id=old["id"])
    got = pp.suggested_replacement(db, wid, pp.reference_for_case(db, old["id"]))
    assert got["reference"]["case_id"] == rerun["id"]
    assert got["method_changed"] is True
    assert (got["previous_method"], got["previous_method_version"]) == ("syn.method.one", "1")


def test_architecture_dependency_must_be_current_and_the_rerun_must_match_scope(db):  # noqa: F811
    from core import well_architecture as wa
    from tests.test_m74_well_architecture import ARCH

    wid = db.test_well_id
    first = wa.save_revision(db, wid, ARCH)
    old = cc.save_case(db, calculator="Architecture consumer", name="SYN arch rev 1",
                       inputs={"architecture_revision_id": {"label": "architecture", "value": first["id"]},
                               "section": {"label": "Section", "value": "8-1/2 in"}},
                       results={"r": 1}, method="syn.architecture.consumer", method_version="1", well_id=wid)
    second = wa.save_revision(db, wid, ARCH, parent_id=first["id"])
    rerun = cc.save_case(db, calculator="Architecture consumer", name="SYN arch rev 2",
                         inputs={"architecture_revision_id": {"label": "architecture", "value": second["id"]},
                                 "section": {"label": "Section", "value": "8-1/2 in"}},
                         results={"r": 2}, method="syn.architecture.consumer", method_version="1", well_id=wid)
    ref = pp.reference_for_case(db, old["id"])
    assert pp.evaluate_reference(db, wid, ref)["state"] == pp.STALE
    got = pp.suggested_replacement(db, wid, ref)
    assert got["reference"]["case_id"] == rerun["id"]
