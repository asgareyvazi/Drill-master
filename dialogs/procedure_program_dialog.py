"""M672: W14 v2 revisioned operational program dialog (structured step editor + review workflow).

Bound to the well it was opened for. Every save is a new immutable revision; workflow buttons follow
``core.procedure_program.TRANSITIONS`` and the service re-checks every rule (the buttons are not the boundary).
Approve asks the user to type the confirmation phrase for the exact revision and content hash.
"""
from __future__ import annotations

import copy
from typing import Callable, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QGridLayout, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton,
                               QTableWidget,
                               QTableWidgetItem, QTabWidget, QVBoxLayout)

from core import procedure_program as pp

COLUMNS = ("Phase", "Activity", "Parallel / reminder", "Caution", "Responsible", "Hold", "Calculation refs",
           "Legacy numbers")
TEXT_KEYS = ("phase", "activity", "parallel", "caution", "responsible")
EDITABLE = (pp.DRAFT, pp.CHANGES_REQUESTED, pp.APPROVED)
BLOCKING_REF_BRUSH = QColor(255, 224, 178)           # amber: a reference that blocks submit / approve


class ProcedureProgramDialog(QDialog):
    def __init__(self, db_manager, well_id: int, *, user_id: Optional[int], has_permission: Callable[[str], bool],
                 parent=None):
        super().__init__(parent)
        self.setObjectName("procedureProgramDialog")
        self.setWindowTitle(f"Operational program (W14 v2, revisioned) - well {well_id}")
        self.db, self.well_id, self.user_id, self.has_permission = db_manager, int(well_id), user_id, has_permission
        self.head: Optional[dict] = None
        self.content: dict = pp.blank_content()
        self.ask_text = lambda title, label: QInputDialog.getText(self, title, label)
        self.ask_confirm = lambda title, text: QMessageBox.question(self, title, text) == QMessageBox.Yes
        self.ask_path = lambda: QFileDialog.getSaveFileName(self, "Export program PDF", "program.pdf",
                                                            "PDF (*.pdf)")[0]
        from core.default_procedure_templates import default_procedure_templates
        self.templates = default_procedure_templates()

        root = QHBoxLayout(self)
        left = QVBoxLayout()
        left.addWidget(QLabel("Programs of this well"))
        self.programs = QListWidget()
        self.programs.itemClicked.connect(lambda item: self.open_program(item.data(Qt.UserRole)))
        left.addWidget(self.programs, 1)
        self.template_combo = QComboBox()
        self.template_combo.addItem("Blank program", None)
        for i, t in enumerate(self.templates):
            self.template_combo.addItem(f"{t['name']} (legacy template - needs review)", i)
        left.addWidget(self.template_combo)
        self.new_btn = QPushButton("New program")
        self.new_btn.clicked.connect(self.new_program)
        left.addWidget(self.new_btn)
        left.addWidget(QLabel("History"))
        self.history_list = QListWidget()
        left.addWidget(self.history_list, 1)
        root.addLayout(left, 1)

        right = QVBoxLayout()
        head = QGridLayout()
        self.title_edit, self.type_edit, self.objective_edit = QLineEdit(), QLineEdit(), QLineEdit()
        for row, (label, edit) in enumerate((("Title", self.title_edit), ("Type", self.type_edit),
                                             ("Objective", self.objective_edit))):
            head.addWidget(QLabel(label), row, 0)
            head.addWidget(edit, row, 1)
        right.addLayout(head)
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.setWordWrap(True)
        right.addWidget(self.table, 3)
        steps = QHBoxLayout()
        self.add_step_btn, self.remove_step_btn = QPushButton("Add step"), QPushButton("Remove step")
        self.up_btn, self.down_btn = QPushButton("Up"), QPushButton("Down")
        self.resolve_btn = QPushButton("Resolve legacy numbers...")
        for b, slot in ((self.add_step_btn, self.add_step), (self.remove_step_btn, self.remove_step),
                        (self.up_btn, lambda: self.move_step(-1)), (self.down_btn, lambda: self.move_step(1)),
                        (self.resolve_btn, self.resolve_flags)):
            b.clicked.connect(slot)
            steps.addWidget(b)
        right.addLayout(steps)
        self.case_combo = QComboBox()
        self.add_ref_btn = QPushButton("Link case to step")
        self.add_ref_btn.clicked.connect(self.link_case)
        self.guided_draft_btn = QPushButton("Guided draft…")
        self.guided_draft_btn.setToolTip(
            "Create a review-only screening draft for this well from the selected CURRENT saved engineering case. "
            "No setpoints or operational sequence are generated.")
        self.guided_draft_btn.clicked.connect(self.draft_from_selected_case)
        self.update_refs_btn = QPushButton("Update stale refs…")
        self.update_refs_btn.setToolTip("Replace references to superseded calculations with the current case of this "
                                        "well (you confirm each change; save a revision to keep it)")
        self.update_refs_btn.clicked.connect(self.update_stale_references)
        self.add_ref_btn.setText("Link case")
        self.add_ref_btn.setToolTip("Link the selected saved engineering case to the current step.")

        # Keep the selection and actions responsive at large font scales: the old single-row toolbar made the
        # minimum dialog width the sum of several long labels and buttons. Full explanations remain in tooltips.
        refs = QGridLayout()
        refs.addWidget(QLabel("Saved case:"), 0, 0)
        refs.addWidget(self.case_combo, 0, 1, 1, 2)
        refs.addWidget(self.add_ref_btn, 1, 0)
        refs.addWidget(self.guided_draft_btn, 1, 1)
        refs.addWidget(self.update_refs_btn, 1, 2)
        refs.setColumnStretch(1, 1)
        right.addLayout(refs)
        flow = QHBoxLayout()
        self.save_btn = QPushButton("Save revision")
        self.submit_btn, self.review_btn = QPushButton("Submit for review"), QPushButton("Mark reviewed")
        self.changes_btn, self.approve_btn = QPushButton("Request changes"), QPushButton("Approve...")
        self.pdf_btn = QPushButton("Export PDF")
        self.save_btn.clicked.connect(self.save)
        self.submit_btn.clicked.connect(lambda: self.act("submit"))
        self.review_btn.clicked.connect(lambda: self.act("review"))
        self.changes_btn.clicked.connect(lambda: self.act("request_changes"))
        self.approve_btn.clicked.connect(lambda: self.act("approve"))
        self.pdf_btn.clicked.connect(self.export_pdf)
        for b in (self.save_btn, self.submit_btn, self.review_btn, self.changes_btn, self.approve_btn, self.pdf_btn):
            flow.addWidget(b)
        right.addLayout(flow)
        self.status = QLabel("Select a program or create one.")
        self.status.setWordWrap(True)
        right.addWidget(self.status)
        self.review_tabs = QTabWidget()
        self.warnings = QPlainTextEdit()
        self.warnings.setObjectName("programReadinessWarnings")
        self.warnings.setReadOnly(True)
        self.review_tabs.addTab(self.warnings, "Readiness / freshness")
        self.checklist_view = QPlainTextEdit()
        self.checklist_view.setObjectName("programHumanReviewChecklist")
        self.checklist_view.setReadOnly(True)
        self.review_tabs.addTab(self.checklist_view, "Human review checklist")
        self.hse_edit = QPlainTextEdit()
        self.hse_edit.setObjectName("programSiteSpecificHseControls")
        self.hse_edit.setPlaceholderText("Replace the guided-draft notice with approved, well-specific HSE controls. "
                                         "Enter one control or hazard/barrier note per line.")
        self.hse_edit.textChanged.connect(self._refresh_state)
        self.review_tabs.addTab(self.hse_edit, "Site-specific HSE controls")
        self.review_tabs.setMaximumHeight(180)
        right.addWidget(self.review_tabs)
        note = QLabel(pp.NOT_SIGNED_NOTE)
        note.setWordWrap(True)
        right.addWidget(note)
        root.addLayout(right, 3)
        self.resize(1100, 680)
        self.reload_programs()
        self.reload_cases()
        self._show()

    # ---- data ------------------------------------------------------------------------------------------------------
    def reload_programs(self) -> None:
        self.programs.clear()
        for row in pp.list_programs(self.db, self.well_id):
            item = QListWidgetItem(f"{row['title']}\n  {row['status']} - r{row['revision']}")
            item.setData(Qt.UserRole, row["program_key"])
            self.programs.addItem(item)

    def reload_cases(self) -> None:
        from core.database import CalculationCase

        self.case_combo.clear()
        with self.db.session_scope() as session:
            for case in session.query(CalculationCase).filter(CalculationCase.well_id == self.well_id).order_by(
                    CalculationCase.id.desc()):
                self.case_combo.addItem(f"#{case.id} {case.name} ({case.method})", case.id)

    def open_program(self, key: str) -> None:
        self.head = pp.latest(self.db, key)
        self.content = copy.deepcopy(self.head["content"])
        self._show()

    def new_program(self) -> None:
        index = self.template_combo.currentData()
        self.head = None
        self.content = (pp.content_from_template(self.templates[index]) if index is not None
                        else pp.blank_content("New program"))
        if index is None:
            self.content["steps"].append(pp.new_step("Hold a pre-job safety meeting."))
        self._show()
        self.status.setText("New program - not saved yet.")

    def draft_from_selected_case(self) -> Optional[dict]:
        """Build a review-only draft linked to one explicit, current case of this well."""
        case_id = self.case_combo.currentData()
        if case_id is None:
            self.status.setText("Guided draft not created: select a saved engineering case for this well first.")
            return None
        if (self.head is not None or self.content.get("steps") or self.content.get("title")) and not self.ask_confirm(
                "Start a guided draft", "Replace the current editor content with a new guided draft? "
                "Unsaved changes will not be retained."):
            return None
        try:
            content = pp.content_from_engineering_cases(self.db, self.well_id, [int(case_id)])
        except (pp.ProgramError, LookupError, ValueError) as exc:
            self.status.setText(f"Guided draft not created: {exc}")
            return None
        self.head = None
        self.content = content
        self.template_combo.setCurrentIndex(0)
        self._show()
        self.review_tabs.setCurrentWidget(self.hse_edit)
        self.programs.clearSelection()
        self.status.setText(
            f"Guided well-specific draft from saved case #{case_id}. Review-only reference is attached; no "
            "operational sequence or numeric setpoint was generated. Replace the visible HSE notice with "
            "site-specific controls and add operator-reviewed procedure steps before submission.")
        return content

    # ---- table <-> content -----------------------------------------------------------------------------------------
    def _show(self) -> None:
        c = self.content
        self.title_edit.setText(c.get("title", ""))
        self.type_edit.setText(c.get("procedure_type", ""))
        self.objective_edit.setText(c.get("objective", ""))
        self.table.setRowCount(len(c["steps"]))
        refs, why, blocking = {}, {}, set()
        if self.head is not None or any(s["calc_refs"] for s in c["steps"]):
            for r in pp.evaluate_references(self.db, self.well_id, c):
                refs.setdefault(r["step"], []).append(f"#{r['case_id']} {r['state']}"
                                                      + (f" [{r['label']}]" if r["label"] else ""))
                why.setdefault(r["step"], []).append(f"case {r['case_id']} ({r['method'] or 'unknown method'}): "
                                                     f"{r['state']}" + (f" - {'; '.join(r['reasons'])}"
                                                                        if r["reasons"] else ""))
                if r["state"] in pp.BLOCKING_REF_STATES:
                    blocking.add(r["step"])
        for i, step in enumerate(c["steps"]):
            for j, key in enumerate(TEXT_KEYS):
                self.table.setItem(i, j, QTableWidgetItem(step[key]))
            hold = QTableWidgetItem("")
            hold.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
            hold.setCheckState(Qt.Checked if step["hold_point"] else Qt.Unchecked)
            self.table.setItem(i, 5, hold)
            for col, text in ((6, "; ".join(refs.get(i + 1, []))),
                              (7, "; ".join(f"{f['text']}: {f['resolution'] or 'UNRESOLVED'}"
                                            for f in step["legacy_flags"]))):
                item = QTableWidgetItem(text)
                item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                if col == 6 and why.get(i + 1):
                    item.setToolTip("\n".join(why[i + 1]))
                    if i + 1 in blocking:
                        item.setBackground(QBrush(BLOCKING_REF_BRUSH))
                self.table.setItem(i, col, item)
        checklist_lines = [f"{item.get('category') or 'Review'} — {item.get('item')}"
                           + (f" (responsible: {item['responsible']})" if item.get("responsible") else "")
                           for item in c.get("checklist") or []]
        self.checklist_view.setPlainText("\n".join(checklist_lines) if checklist_lines else
                                         "No checklist has been recorded; add human-reviewed steps before submission.")
        self.hse_edit.setPlainText("\n".join(c.get("hse") or []))
        self.history_list.clear()
        if self.head is not None:
            for r in pp.history(self.db, self.head["program_key"]):
                self.history_list.addItem(f"r{r['revision']} {r['action']} -> {r['status']} by {r['actor_name']}"
                                          + (f": {r['comment']}" if r["comment"] else ""))
        self._refresh_state()

    def collect(self) -> dict:
        c = copy.deepcopy(self.content)
        c["title"], c["procedure_type"] = self.title_edit.text(), self.type_edit.text()
        c["objective"] = self.objective_edit.text()
        c["hse"] = [line.strip() for line in self.hse_edit.toPlainText().splitlines() if line.strip()]
        for i, step in enumerate(c["steps"]):
            for j, key in enumerate(TEXT_KEYS):
                item = self.table.item(i, j)
                step[key] = item.text() if item is not None else ""
            hold = self.table.item(i, 5)
            step["hold_point"] = bool(hold is not None and hold.checkState() == Qt.Checked)
        return c

    def _refresh_state(self) -> None:
        status = self.head["status"] if self.head else None
        editable = status is None or status in EDITABLE
        allowed = pp.TRANSITIONS.get(status, {}) if status else {}
        for w in (self.title_edit, self.type_edit, self.objective_edit, self.hse_edit):
            w.setReadOnly(not editable)
        self.update_refs_btn.setEnabled(editable)
        self.table.setEditTriggers(QTableWidget.AllEditTriggers if editable else QTableWidget.NoEditTriggers)
        for b in (self.add_step_btn, self.remove_step_btn, self.up_btn, self.down_btn, self.resolve_btn,
                  self.add_ref_btn, self.save_btn):
            b.setEnabled(editable)
        self.save_btn.setText("Save as new draft revision" if status == pp.APPROVED else "Save revision")
        self.submit_btn.setEnabled("submit" in allowed)
        self.review_btn.setEnabled("review" in allowed)
        self.changes_btn.setEnabled("request_changes" in allowed)
        self.approve_btn.setEnabled("approve" in allowed)
        self.pdf_btn.setEnabled(self.head is not None)
        ready = pp.readiness(self.db, self.well_id, self.collect())
        lines = [f"BLOCKING: {b}" for b in ready["blocking"]] + ready["warnings"]
        self.warnings.setPlainText("\n".join(lines) if lines else "No blocking problems or warnings.")

    # ---- editing ---------------------------------------------------------------------------------------------------
    def _sync(self) -> None:
        self.content = self.collect()

    def _row(self) -> int:
        return self.table.currentRow()

    def add_step(self) -> None:
        self._sync()
        self.content["steps"].append(pp.new_step(""))
        self._show()
        self.table.setCurrentCell(len(self.content["steps"]) - 1, 1)

    def remove_step(self) -> None:
        row = self._row()
        if row < 0:
            return
        self._sync()
        del self.content["steps"][row]
        self._show()

    def move_step(self, delta: int) -> None:
        row, steps = self._row(), None
        if row < 0:
            return
        self._sync()
        steps = self.content["steps"]
        other = row + delta
        if 0 <= other < len(steps):
            steps[row], steps[other] = steps[other], steps[row]
            self._show()
            self.table.setCurrentCell(other, 1)

    def resolve_flags(self) -> None:
        row = self._row()
        if row < 0:
            self.status.setText("Select a step with legacy numbers first.")
            return
        self._sync()
        pending = [f for f in self.content["steps"][row]["legacy_flags"] if not f["resolution"].strip()]
        for flag in pending:
            text, ok = self.ask_text("Resolve legacy template number",
                                     f"Step {row + 1}: {flag['text']!r} - confirm or replace it for this well "
                                     "(a note is required):")
            if not ok or not (text or "").strip():
                break
            flag["resolution"] = text.strip()
        self._show()

    def resolve_checklist_flags(self, note: str) -> int:
        """Resolve every checklist legacy number with one note (the dialog's checklist view is the PDF/preview)."""
        self._sync()
        count = 0
        for item in self.content["checklist"]:
            for flag in item["legacy_flags"]:
                if not flag["resolution"].strip():
                    flag["resolution"], count = note, count + 1
        self._show()
        return count

    def link_case(self) -> None:
        row, case_id = self._row(), self.case_combo.currentData()
        if row < 0 or case_id is None:
            self.status.setText("Select a step and a calculation case of this well.")
            return
        self._sync()
        ref = pp.reference_for_case(self.db, case_id)
        refs = self.content["steps"][row]["calc_refs"]
        if all(r["case_id"] != ref["case_id"] for r in refs):
            refs.append(ref)
        self._show()

    def update_stale_references(self) -> int:
        """Phase 16: offer the current successor of every STALE reference; apply only what the engineer confirms.

        A STALE reference without a CURRENT successor (e.g. the survey changed and nothing was re-run) is listed as
        needing a re-run in Calc History. Changes stay in the editor until a revision is saved.
        """
        self._sync()
        proposals, rerun = [], []
        for r in pp.evaluate_references(self.db, self.well_id, self.content):
            if r["state"] != pp.STALE:
                continue
            ref = next(x for x in self.content["steps"][r["step"] - 1]["calc_refs"] if x["case_id"] == r["case_id"])
            new = pp.suggested_replacement(self.db, self.well_id, ref)
            if new is None:
                rerun.append(f"step {r['step']}: case {r['case_id']} - {'; '.join(r['reasons'])}")
            else:
                proposals.append((r["step"], r["case_id"], new))
        if not proposals and not rerun:
            self.status.setText("No stale calculation reference in this program.")
            return 0
        applied = 0
        if proposals:
            def proposal_line(step, old, suggestion):
                new_ref = suggestion["reference"]
                line = f"step {step}: case {old} -> case {new_ref['case_id']} ({new_ref['method'] or 'no method'})"
                if suggestion.get("method_changed"):
                    previous = f"{suggestion['previous_method'] or 'no method'}@{suggestion['previous_method_version'] or 'unversioned'}"
                    current = f"{new_ref['method'] or 'no method'}@{new_ref['method_version'] or 'unversioned'}"
                    line += f" [METHOD/VERSION CHANGE: {previous} -> {current}]"
                return line

            lines = "\n".join(proposal_line(step, old, suggestion)
                              for step, old, suggestion in proposals)
            if self.ask_confirm("Update stale references", f"Replace these references?\n{lines}"):
                for step, old, suggestion in proposals:
                    self.content = pp.replace_reference(self.content, step, old, suggestion["reference"])
                    applied += 1
        self._show()
        parts = [f"{applied} reference(s) updated - save a revision to keep them."] if applied else []
        if proposals and not applied:
            parts.append("No reference changed.")
        if rerun:
            parts.append("Re-run needed in Calc History (no current case yet): " + " | ".join(rerun))
        self.status.setText(" ".join(parts))
        return applied

    # ---- persistence and workflow ----------------------------------------------------------------------------------
    def save(self) -> Optional[dict]:
        content = self.collect()
        try:
            if self.head is None:
                self.head = pp.create_program(self.db, self.well_id, content, user_id=self.user_id,
                                              has_permission=self.has_permission)
            else:
                self.head = pp.revise(self.db, self.head["program_key"], content, user_id=self.user_id,
                                      has_permission=self.has_permission, expected_revision=self.head["revision"])
        except (pp.ProgramError, PermissionError) as exc:
            self.status.setText(f"Not saved: {exc}")
            return None
        self.content = copy.deepcopy(self.head["content"])
        self.reload_programs()
        self._show()
        self.status.setText(f"Saved revision r{self.head['revision']} ({self.head['status']}).")
        return self.head

    def act(self, action: str) -> Optional[dict]:
        if self.head is None:
            return None
        comment, confirmation = "", None
        if action == "request_changes":
            comment, ok = self.ask_text("Request changes", "What must change (required)?")
            if not ok:
                return None
        if action == "approve":
            phrase = pp.approval_phrase(self.head)
            confirmation, ok = self.ask_text("Approve program revision",
                                             f"{pp.NOT_SIGNED_NOTE}\nType {phrase} to approve this exact content:")
            if not ok:
                return None
        try:
            self.head = pp.transition(self.db, self.head["program_key"], action, user_id=self.user_id,
                                      has_permission=self.has_permission, comment=comment or "",
                                      confirmation=confirmation, expected_revision=self.head["revision"])
        except (pp.ProgramError, PermissionError) as exc:
            self.status.setText(f"Not done: {exc}")
            return None
        self.content = copy.deepcopy(self.head["content"])
        self.reload_programs()
        self._show()
        self.status.setText(f"{action.replace('_', ' ').capitalize()}: now {self.head['status']} "
                            f"(r{self.head['revision']}).")
        return self.head

    def export_pdf(self) -> Optional[str]:
        if self.head is None:
            return None
        path = self.ask_path()
        if not path:
            return None
        pp.export_pdf(self.db, self.head, path)
        self.status.setText(f"PDF written: {path}")
        return path
