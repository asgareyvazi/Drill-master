"""M672-M674: real MainWindow journey for the W14 v2 revisioned program (Linux offscreen Qt, SYNTHETIC data).

Procedures tab -> "Revisioned program (v2)..." -> new program from the legacy 7" liner template -> submit refused
(unresolved legacy numbers) -> numbers resolved, a calculation case of the well linked, a hold point set ->
submit -> the author may not review -> a second user reviews -> a third user approves only with the typed phrase ->
PDF -> an edit after approval becomes a new draft revision. Not Windows or desktop acceptance; not a signature.
"""
from __future__ import annotations

from test_m70_selection_audit import _pump, window  # noqa: F401  (module fixture reused)

NOTE = "confirmed for SYN-ALPHA by the journey engineer"


def test_w14_program_journey(window, tmp_path):  # noqa: F811
    from PySide6.QtCore import Qt

    from core import procedure_program as pp
    from core.database import User
    from core.permissions import permissions
    from dialogs.procedure_program_dialog import ProcedureProgramDialog

    win, db, ids = window
    admin = permissions.user
    people = {}
    with db.session_scope() as session:
        for name in ("reviewer", "approver"):
            user = User(username=f"syn_w14_{name}", password_hash="x", full_name=f"SYN W14 {name.title()}",
                        role="supervisor", is_active=True)
            session.add(user)
            session.flush()
            people[name] = {"id": user.id, "username": user.username, "role": "supervisor"}
    dialog = None
    try:
        win.navigate_to({"type": "well", "id": ids["alpha"]})
        _pump(0.4)
        win.tab_widget.setCurrentWidget(win.procedure_widget)
        _pump(0.4)
        tab = win.procedure_widget
        assert tab.current_well_id == ids["alpha"]
        assert "NOT a workflow approval" in tab.editor_page.status_combo.toolTip()
        tab.program_btn.click()
        _pump(0.2)
        dialog = tab.findChild(ProcedureProgramDialog, "procedureProgramDialog")
        assert dialog is not None and dialog.isVisible() and dialog.well_id == ids["alpha"]
        assert not dialog.submit_btn.isEnabled() and not dialog.approve_btn.isEnabled()

        dialog.template_combo.setCurrentIndex(1)                      # the legacy 7" liner template
        dialog.new_btn.click()
        assert dialog.table.rowCount() == 12 and "BLOCKING" in dialog.warnings.toPlainText()
        assert "300-500 psi: UNRESOLVED" in dialog.table.item(5, 7).text()
        dialog.save_btn.click()
        assert dialog.head["status"] == pp.DRAFT and dialog.programs.count() == 1
        dialog.submit_btn.click()
        assert "Not done: VALIDATION: cannot submit" in dialog.status.text()
        assert dialog.head["revision"] == 1

        dialog.ask_text = lambda _title, _label: (NOTE, True)
        for row, step in enumerate(dialog.content["steps"]):
            if step["legacy_flags"]:
                dialog.table.setCurrentCell(row, 1)
                dialog.resolve_btn.click()
        assert dialog.resolve_checklist_flags(NOTE) == 1
        assert "300-500 psi: " + NOTE in dialog.table.item(5, 7).text()
        dialog.table.setCurrentCell(0, 1)
        assert dialog.case_combo.count() >= 1
        dialog.add_ref_btn.click()
        assert "CURRENT" in dialog.table.item(0, 6).text()
        dialog.table.item(0, 4).setText("SYN Driller")
        dialog.table.item(8, 5).setCheckState(Qt.Checked)
        assert dialog.warnings.toPlainText().count("BLOCKING") == 0
        dialog.save_btn.click()
        assert dialog.head["revision"] == 2 and dialog.head["content"]["steps"][8]["hold_point"] is True
        assert dialog.head["content"]["steps"][0]["responsible"] == "SYN Driller"
        dialog.submit_btn.click()
        assert dialog.head["status"] == pp.IN_REVIEW and not dialog.save_btn.isEnabled()
        dialog.review_btn.click()
        assert "author of this content may not review" in dialog.status.text()

        permissions.set_user(people["reviewer"])
        dialog.user_id = people["reviewer"]["id"]
        dialog.review_btn.click()
        assert dialog.head["status"] == pp.REVIEWED and dialog.approve_btn.isEnabled()

        permissions.set_user(people["approver"])
        dialog.user_id = people["approver"]["id"]
        dialog.ask_text = lambda _title, _label: ("APPROVE", True)
        dialog.approve_btn.click()
        assert "type the confirmation phrase" in dialog.status.text() and dialog.head["status"] == pp.REVIEWED
        phrase = pp.approval_phrase(dialog.head)
        dialog.ask_text = lambda _title, _label: (phrase, True)
        dialog.approve_btn.click()
        assert dialog.head["status"] == pp.APPROVED and dialog.head["actor_name"] == "SYN W14 Approver"
        assert dialog.save_btn.text() == "Save as new draft revision"

        pdf = tmp_path / "w14_program.pdf"
        dialog.ask_path = lambda: str(pdf)
        dialog.pdf_btn.click()
        assert pdf.read_bytes().startswith(b"%PDF") and "PDF written" in dialog.status.text()

        dialog.table.item(1, 3).setText("SYN amendment after approval")
        dialog.save_btn.click()
        key = dialog.head["program_key"]
        assert dialog.head["status"] == pp.DRAFT and dialog.head["content_revision"] == 3
        assert [r["action"] for r in pp.history(db, key)] == ["create", "revise", "submit", "review", "approve",
                                                               "revise"]
        assert pp.approved_revision(db, key)["superseded_by"] == dialog.head["id"]
        assert dialog.history_list.count() == 6
    finally:
        permissions.set_user(admin)
        if dialog is not None:
            dialog.close()
            _pump(0.2)
