"""M665-M674: W14 v2 operational program - schema, legacy-template review, immutable revisions, references,
workflow with human-only approval, PDF export. SYNTHETIC well, users and calculation cases only.

The built-in templates stay byte-identical (test_default_procedure_templates pins their hash); the review
classification is an overlay. "Approved" is a DrillMaster workflow state, not a signature (P16).
"""
from __future__ import annotations

import json
import sqlite3
from html import escape

import pytest

from core import calculation_cases as cc
from core import procedure_program as pp
from core import survey_revisions as sr
from core.default_procedure_templates import default_procedure_templates
from tests.test_default_procedure_templates import PRE_EXTRACTION_SHA256, _digest
from tests.test_m73_contracts_history import db  # noqa: F401

EDIT_ONLY = {pp.EDIT_PERMISSION}


def allow(_permission):
    return True


def edit_only(permission):
    return permission in EDIT_ONLY


@pytest.fixture
def people(db):  # noqa: F811
    from core.database import User

    ids = {}
    with db.session_scope() as session:
        for name in ("author", "reviewer", "approver", "retired"):
            user = User(username=f"syn_{name}", password_hash="x", full_name=f"SYN {name.title()}",
                        is_active=name != "retired")
            session.add(user)
            session.flush()
            ids[name] = user.id
    return ids


def _resolved(content, note="confirmed for SYN-C-01 by the author"):
    for part in content["steps"] + content["checklist"]:
        for flag in part["legacy_flags"]:
            flag["resolution"] = note
    return content


def _blank(title="SYN program", steps=2):
    content = pp.blank_content(title, "tripping")
    content["steps"] = [pp.new_step(f"SYN step {i + 1}") for i in range(steps)]
    return content


# ---- M666 legacy templates -----------------------------------------------------------------------------------------
def test_every_builtin_template_is_classified_legacy_and_its_numbers_are_listed():
    register = pp.legacy_review_register()
    assert [r["name"] for r in register] == [t["name"] for t in default_procedure_templates()]
    assert all(r["classification"] == pp.LEGACY_CLASSIFICATION for r in register)
    assert [r["flag_count"] for r in register] == [12, 1, 0, 4, 1, 1]
    liner = register[0]
    assert liner["name_numbers"] == ['7"']
    numbers = {n for s in liner["steps"] for n in s["numbers"]}
    assert {"300-500 psi", "8 stands/hr", "10klb", "1500 psi", "3000 psi", "20 turns", '5"'} <= numbers
    assert register[3]["checklist"][0]["numbers"] == ["200 psi"]
    assert {n for s in register[3]["steps"] for n in s["numbers"]} == {"200-300 psi", "5 min", "10 minutes"}


def test_the_templates_themselves_are_not_changed():
    templates = default_procedure_templates()
    for t in templates:
        pp.classify_template(t)
        pp.content_from_template(t)
    assert _digest(templates) == PRE_EXTRACTION_SHA256


def test_number_scanner_ignores_specification_names_and_step_text_without_numbers():
    assert pp.legacy_numbers("Refer to API Spec 5CT.") == []
    assert pp.legacy_numbers("Hold for 10 minutes; max 8 stands/hr.") == ["10 minutes", "8 stands/hr"]
    assert pp.legacy_numbers("pressure 1.5-2.5 psi then 3000 psi") == ["1.5-2.5 psi", "3000 psi"]


def test_program_from_a_template_carries_unresolved_flags_on_steps_and_checklist():
    content = pp.content_from_template(default_procedure_templates()[0])
    assert content["template"]["classification"] == pp.LEGACY_CLASSIFICATION
    step6 = content["steps"][5]
    assert [f["text"] for f in step6["legacy_flags"]] == ["5 joints", "7 joints", "8 stands/hr", "300-500 psi"]
    assert all(f["resolution"] == "" for f in step6["legacy_flags"])
    tong = next(c for c in content["checklist"] if c["legacy_flags"])
    assert tong["legacy_flags"] == [{"text": '7"', "resolution": ""}]


# ---- M667 schema ---------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("mutate,fragment", [
    (lambda c: c.update(title="  "), "title is required"),
    (lambda c: c.update(schema="w14.program/9"), "unsupported program schema"),
    (lambda c: c["steps"][1].update(uid=c["steps"][0]["uid"]), "duplicate step uid"),
    (lambda c: c["steps"][0].update(activity=""), "step 1 activity is required"),
    (lambda c: c["steps"][0].update(hold_point="yes"), "hold_point must be true or false"),
    (lambda c: c["steps"][0].update(calc_refs=[{"kind": "calculation_case", "case_id": "7"}]), "integer case_id"),
    (lambda c: c["steps"][0].update(caution="x" * (pp.MAX_TEXT + 1)), "longer than"),
    (lambda c: c["checklist"].append({"item": ""}), "checklist item 1 is required"),
])
def test_invalid_content_is_refused(mutate, fragment):
    content = _blank()
    mutate(content)
    with pytest.raises(pp.ProgramError, match=fragment):
        pp.normalise(content)


def test_missing_optional_text_stays_empty_and_the_hash_is_canonical():
    content = {"title": "SYN", "steps": [{"uid": "a", "activity": "do"}]}
    out = pp.normalise(content)
    assert out["steps"][0]["caution"] == "" and out["steps"][0]["responsible"] == "" and out["objective"] == ""
    assert out["schema"] == pp.SCHEMA_VERSION and out["template"] is None
    reordered = json.loads(json.dumps(out))
    assert pp.content_sha256(reordered) == pp.content_sha256(out) == pp.content_sha256(pp.normalise(out))
    out["steps"][0]["caution"] = "changed"
    assert pp.content_sha256(out) != pp.content_sha256(reordered)


# ---- M669-M670 workflow --------------------------------------------------------------------------------------------
def test_full_workflow_with_four_eyes_and_human_approval(db, people):  # noqa: F811
    wid = db.test_well_id
    row = pp.create_program(db, wid, pp.content_from_template(default_procedure_templates()[3]),
                            user_id=people["author"], has_permission=allow)
    key = row["program_key"]
    assert (row["status"], row["revision"], row["content_revision"], row["action"]) == (pp.DRAFT, 1, 1, "create")
    with pytest.raises(pp.ProgramError, match="200-300 psi.*not resolved"):
        pp.transition(db, key, "submit", user_id=people["author"], has_permission=allow)
    row = pp.revise(db, key, _resolved(row["content"]), user_id=people["author"], has_permission=allow,
                    expected_revision=1)
    assert (row["status"], row["content_revision"]) == (pp.DRAFT, 2)
    row = pp.transition(db, key, "submit", user_id=people["author"], has_permission=edit_only)
    assert row["status"] == pp.IN_REVIEW and row["content_sha256"] == pp.history(db, key)[1]["content_sha256"]
    with pytest.raises(pp.ProgramError, match="author of this content may not review"):
        pp.transition(db, key, "review", user_id=people["author"], has_permission=allow)
    with pytest.raises(pp.ProgramError, match="cannot 'approve' a program in status 'In Review'"):
        pp.transition(db, key, "approve", user_id=people["approver"], has_permission=allow)
    row = pp.transition(db, key, "review", user_id=people["reviewer"], has_permission=edit_only)
    assert row["status"] == pp.REVIEWED
    with pytest.raises(pp.ProgramError, match="needs the 'can_approve_reports' permission"):
        pp.transition(db, key, "approve", user_id=people["approver"], has_permission=edit_only,
                      confirmation=pp.approval_phrase(row))
    with pytest.raises(pp.ProgramError, match="reviewer may not also approve"):
        pp.transition(db, key, "approve", user_id=people["reviewer"], has_permission=allow,
                      confirmation=pp.approval_phrase(row))
    with pytest.raises(pp.ProgramError, match="author of this content may not approve"):
        pp.transition(db, key, "approve", user_id=people["author"], has_permission=allow,
                      confirmation=pp.approval_phrase(row))
    for wrong in (None, "", "APPROVE", f"APPROVE r{row['revision']} 000000000000",
                  f"APPROVE r{row['revision'] - 1} {row['content_sha256'][:12]}"):
        with pytest.raises(pp.ProgramError, match="type the confirmation phrase"):
            pp.transition(db, key, "approve", user_id=people["approver"], has_permission=allow, confirmation=wrong)
    assert pp.approval_phrase(row) == f"APPROVE r{row['revision']} {row['content_sha256'][:12]}"
    row = pp.transition(db, key, "approve", user_id=people["approver"], has_permission=allow,
                        confirmation=pp.approval_phrase(row))
    assert (row["status"], row["revision"], row["actor_name"]) == (pp.APPROVED, 5, "SYN Approver")
    assert pp.approved_revision(db, key)["superseded_by"] is None
    amended = row["content"]
    amended["steps"][0]["caution"] = "SYN amendment after approval"
    draft = pp.revise(db, key, amended, user_id=people["reviewer"], has_permission=allow, comment="amendment")
    assert (draft["status"], draft["content_revision"]) == (pp.DRAFT, 3)
    assert pp.approved_revision(db, key)["superseded_by"] == draft["id"]
    assert [r["action"] for r in pp.history(db, key)] == ["create", "revise", "submit", "review", "approve", "revise"]
    with pytest.raises(pp.ProgramError, match="author of this content may not review"):
        pp.transition(db, key, "submit", user_id=people["reviewer"], has_permission=allow)
        pp.transition(db, key, "review", user_id=people["reviewer"], has_permission=allow)


def test_request_changes_needs_a_comment_and_returns_to_draft_by_revision(db, people):  # noqa: F811
    row = pp.create_program(db, db.test_well_id, _blank(), user_id=people["author"], has_permission=allow)
    key = row["program_key"]
    pp.transition(db, key, "submit", user_id=people["author"], has_permission=allow)
    with pytest.raises(pp.ProgramError, match="comment is required"):
        pp.transition(db, key, "request_changes", user_id=people["reviewer"], has_permission=allow, comment=" ")
    row = pp.transition(db, key, "request_changes", user_id=people["reviewer"], has_permission=allow,
                        comment="add a hold point before step 2")
    assert row["status"] == pp.CHANGES_REQUESTED and row["comment"] == "add a hold point before step 2"
    with pytest.raises(pp.ProgramError, match="cannot 'submit'"):
        pp.transition(db, key, "submit", user_id=people["author"], has_permission=allow)
    content = row["content"]
    content["steps"][1]["hold_point"] = True
    row = pp.revise(db, key, content, user_id=people["author"], has_permission=allow)
    assert row["status"] == pp.DRAFT and row["content"]["steps"][1]["hold_point"] is True


@pytest.mark.parametrize("user", [None, True, 999_999, "retired"])
def test_actions_need_a_named_active_user(db, people, user):  # noqa: F811
    user_id = people.get(user, user) if isinstance(user, str) else user
    with pytest.raises(pp.ProgramError, match="named user is required|does not exist or is not active"):
        pp.create_program(db, db.test_well_id, _blank(), user_id=user_id, has_permission=allow)


def test_conflicts_no_op_revisions_unknown_actions_and_permissions(db, people):  # noqa: F811
    row = pp.create_program(db, db.test_well_id, _blank(), user_id=people["author"], has_permission=allow)
    key = row["program_key"]
    with pytest.raises(pp.ProgramError, match="nothing changed"):
        pp.revise(db, key, row["content"], user_id=people["author"], has_permission=allow)
    with pytest.raises(pp.ProgramError, match="CONFLICT"):
        pp.transition(db, key, "submit", user_id=people["author"], has_permission=allow, expected_revision=7)
    for action in ("revise", "sign", "approve_all"):
        with pytest.raises(pp.ProgramError, match="unknown workflow action"):
            pp.transition(db, key, action, user_id=people["author"], has_permission=allow)
    with pytest.raises(pp.ProgramError, match="PERMISSION"):
        pp.create_program(db, db.test_well_id, _blank(), user_id=people["author"], has_permission=lambda _p: False)
    with pytest.raises(pp.ProgramError, match="does not exist"):
        pp.create_program(db, db.test_well_id + 999, _blank(), user_id=people["author"], has_permission=allow)
    assert len(pp.history(db, key)) == 1


def test_rows_are_immutable_for_every_writer(db, people):  # noqa: F811
    row = pp.create_program(db, db.test_well_id, _blank(), user_id=people["author"], has_permission=allow)
    con = sqlite3.connect(db.db_path)
    try:
        for sql in ("UPDATE procedure_program_revisions SET status = 'Approved' WHERE id = ?",
                    "UPDATE procedure_program_revisions SET content_json = '{}' WHERE id = ?",
                    "DELETE FROM procedure_program_revisions WHERE id = ?"):
            with pytest.raises(sqlite3.DatabaseError, match="immutable|deleted only with its owner"):
                con.execute(sql, (row["id"],))
        with pytest.raises(sqlite3.DatabaseError, match="cannot be replaced"):
            con.execute("INSERT OR REPLACE INTO procedure_program_revisions (id, well_id, program_key, revision, "
                        "content_revision, action, status, schema_version, title, content_json, content_sha256, "
                        "actor_name, created_at) VALUES (?, ?, 'k', 1, 1, 'approve', 'Approved', 'x', 't', '{}', "
                        "'0', 'robot', '2026-01-01')", (row["id"], db.test_well_id))
    finally:
        con.close()
    assert pp.latest(db, row["program_key"])["status"] == pp.DRAFT


def test_data_layer_policy_is_insert_only():
    from core import authorization as az

    policy = az.TABLE_POLICY["procedure_program_revisions"]
    assert policy.write == (az.NOBODY,) and policy.delete == (az.DELETE_WELL,)
    assert set(policy.insert) == {az.EDIT, az.APPROVE}


# ---- M668 calculation references -----------------------------------------------------------------------------------
def _other_well(db):  # noqa: F811
    from core.database import Well

    with db.session_scope() as session:
        base = session.get(Well, db.test_well_id)
        other = Well(name="SYN-C-02", code="SYN-C-02", project_id=base.project_id)
        session.add(other)
        session.flush()
        return other.id


def test_reference_states(db, people):  # noqa: F811
    wid = db.test_well_id
    hyd = cc.save_case(db, calculator="Hydraulics", name="SYN hyd", inputs={"q": 1}, results={"p": 2},
                       method="w13.hydraulics.circulating_system", method_version="1", well_id=wid)
    quick = cc.save_case(db, calculator="Quick Calc", name="SYN quick", inputs={"a": 1}, results={"r": 1},
                         well_id=wid)
    glob = cc.save_case(db, calculator="Quick Calc", name="SYN global", inputs={"a": 1}, results={"r": 1})
    other = cc.save_case(db, calculator="Quick Calc", name="SYN other", inputs={"a": 1}, results={"r": 1},
                         well_id=_other_well(db))
    ref = pp.reference_for_case(db, hyd["id"])
    assert ref["results_sha256"] == pp.results_sha256({"p": 2}) and ref["method"] == "w13.hydraulics.circulating_system"
    state = pp.evaluate_reference(db, wid, ref)
    assert (state["state"], state["label"]) == (pp.CURRENT, "SCREENING")
    assert pp.evaluate_reference(db, wid, pp.reference_for_case(db, glob["id"]))["state"] == pp.NOT_WELL_SPECIFIC
    assert pp.evaluate_reference(db, wid, pp.reference_for_case(db, other["id"]))["state"] == pp.FOREIGN_WELL
    assert pp.evaluate_reference(db, wid, dict(ref, case_id=987_654))["state"] == pp.MISSING
    assert pp.evaluate_reference(db, wid, dict(ref, results_sha256="0" * 64))["state"] == pp.ALTERED
    q = pp.reference_for_case(db, quick["id"])
    assert pp.evaluate_reference(db, wid, q)["state"] == pp.CURRENT
    newer = cc.save_case(db, calculator="Quick Calc", name="SYN quick 2", inputs={"a": 2}, results={"r": 2},
                         well_id=wid)
    stale = pp.evaluate_reference(db, wid, q)
    assert stale["state"] == pp.STALE and f"case {newer['id']}" in stale["reasons"][0]
    child = cc.save_case(db, calculator="Hydraulics", name="SYN hyd clone", inputs={"q": 1}, results={"p": 2},
                         method="w13.hydraulics.circulating_system", method_version="1", well_id=wid,
                         parent_id=hyd["id"])
    stale = pp.evaluate_reference(db, wid, ref)
    assert stale["state"] == pp.STALE and stale["reasons"] == [f"case {child['id']} was derived from it "
                                                               "(clone / recalculation)"]
    with pytest.raises(pp.ProgramError, match="does not exist"):
        pp.reference_for_case(db, 987_654)


def test_a_case_on_an_old_survey_revision_is_stale(db):  # noqa: F811
    wid = db.test_well_id
    rows = [{"md": 0.0, "inc": 0.0, "azi": 0.0}, {"md": 300.0, "inc": 3.0, "azi": 40.0}]
    first = sr.save_revision(db, wid, rows, azimuth_reference="grid", depth_datum="RKB")
    case = cc.save_case(db, calculator="Weight", name="SYN weight", inputs={"extra:survey": {
        "label": "survey", "value": {"revision_id": first["id"]}}}, results={"w": 1}, well_id=wid)
    ref = pp.reference_for_case(db, case["id"])
    assert pp.evaluate_reference(db, wid, ref)["state"] == pp.CURRENT
    second = sr.save_revision(db, wid, rows + [{"md": 600.0, "inc": 6.0, "azi": 41.0}], mode="replace",
                              parent_id=first["id"], azimuth_reference="grid", depth_datum="RKB")
    state = pp.evaluate_reference(db, wid, ref)
    assert (first["revision"], second["revision"]) == (1, 2)
    assert state["state"] == pp.STALE
    assert len(state["reasons"]) == 1
    assert state["reasons"][0].startswith(
        "Uses survey revision 1; 1 newer revision(s) exist, the newest is revision 2 "
        "(a correction / continuation of the one used).")
    assert "NOT recalculated" in state["reasons"][0]


def test_stale_references_block_submit_and_a_reference_going_stale_blocks_approval(db, people):  # noqa: F811
    wid = db.test_well_id
    case = cc.save_case(db, calculator="Hydraulics", name="SYN hyd", inputs={"q": 1}, results={"p": 2},
                        method="w13.hydraulics.circulating_system", method_version="1", well_id=wid)
    content = _blank()
    content["steps"][0]["calc_refs"] = [pp.reference_for_case(db, case["id"])]
    row = pp.create_program(db, wid, content, user_id=people["author"], has_permission=allow)
    key = row["program_key"]
    ready = pp.readiness(db, wid, row["content"])
    assert ready["blocking"] == [] and any("SCREENING result - not a design approval" in w for w in ready["warnings"])
    pp.transition(db, key, "submit", user_id=people["author"], has_permission=allow)
    row = pp.transition(db, key, "review", user_id=people["reviewer"], has_permission=allow)
    cc.save_case(db, calculator="Hydraulics", name="SYN hyd 2", inputs={"q": 2}, results={"p": 3},
                 method="w13.hydraulics.circulating_system", method_version="1", well_id=wid)
    with pytest.raises(pp.ProgramError, match="cannot approve: step 1: calculation case .* is STALE"):
        pp.transition(db, key, "approve", user_id=people["approver"], has_permission=allow,
                      confirmation=pp.approval_phrase(row))
    assert pp.latest(db, key)["status"] == pp.REVIEWED
    with pytest.raises(pp.ProgramError, match="FOREIGN_WELL|NOT_WELL_SPECIFIC|STALE"):
        fresh = _blank("SYN second")
        fresh["steps"][0]["calc_refs"] = [pp.reference_for_case(db, case["id"])]
        second = pp.create_program(db, wid, fresh, user_id=people["author"], has_permission=allow)
        pp.transition(db, second["program_key"], "submit", user_id=people["author"], has_permission=allow)


# ---- M671 report / PDF ---------------------------------------------------------------------------------------------
def test_html_and_pdf_state_the_status_hash_warnings_and_not_signed(db, people, tmp_path):  # noqa: F811
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    row = pp.create_program(db, db.test_well_id, pp.content_from_template(default_procedure_templates()[4]),
                            user_id=people["author"], has_permission=allow)
    html = pp.render_html(db, row)
    assert "NOT APPROVED" in html and escape(pp.NOT_SIGNED_NOTE) in html and row["content_sha256"] in html
    assert "BLOCKING: step 4: legacy template number" in html and "UNRESOLVED" in html
    assert "LEGACY TEMPLATE - NEEDS ENGINEERING REVIEW" in html
    key = row["program_key"]
    row = pp.revise(db, key, _resolved(row["content"]), user_id=people["author"], has_permission=allow)
    pp.transition(db, key, "submit", user_id=people["author"], has_permission=allow)
    row = pp.transition(db, key, "review", user_id=people["reviewer"], has_permission=allow)
    row = pp.transition(db, key, "approve", user_id=people["approver"], has_permission=allow,
                        confirmation=pp.approval_phrase(row))
    html = pp.render_html(db, row)
    assert "Status: Approved (DrillMaster workflow)" in html and "NOT APPROVED" not in html
    assert "NOT a signature" in html and "approve &rarr; Approved by SYN Approver" in html
    out = pp.export_pdf(db, row, str(tmp_path / "program.pdf"))
    data = (tmp_path / "program.pdf").read_bytes()
    assert out.endswith("program.pdf") and data.startswith(b"%PDF") and len(data) > 2000
    assert app is not None


# ---- M673 provenance: the well package lists program approvals as workflow records -------------------------------
def test_well_package_lists_program_heads_and_their_approval(db, people, tmp_path):  # noqa: F811
    import csv
    from types import SimpleNamespace

    from core import well_package as wpk

    row = pp.create_program(db, db.test_well_id, _blank("SYN packaged"), user_id=people["author"],
                            has_permission=allow)
    key = row["program_key"]
    pp.transition(db, key, "submit", user_id=people["author"], has_permission=allow)
    row = pp.transition(db, key, "review", user_id=people["reviewer"], has_permission=allow)
    pp.transition(db, key, "approve", user_id=people["approver"], has_permission=allow,
                  confirmation=pp.approval_phrase(row))
    part = wpk._approvals(db, SimpleNamespace(well_id=db.test_well_id, wellbore_id=None),
                          {"wellbore_id": None, "wellbore": None}, str(tmp_path))
    with open(tmp_path / "approvals.csv", encoding="utf-8") as handle:
        rows = list(csv.reader(handle))
    program = next(r for r in rows if r and r[0] == "Program 'SYN packaged' (W14 v2)")
    assert program[4] == pp.APPROVED and "by SYN Approver" in program[5] and "not a signature" in program[5]
    assert program[6].startswith("revision 4 (content 1, SHA-256 ") and program[7] == "none (named-user workflow)"
    assert "procedure_program_revisions" in part.sources and part.rows >= 1
