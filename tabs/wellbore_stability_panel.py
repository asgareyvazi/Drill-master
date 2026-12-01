"""Planning › Wellbore Stability: the mud-weight window workspace (Phase 9).

UI only: the inputs are read as text (an empty field is MISSING, never zero), ``core.wellbore_stability.evaluate``
does every calculation, and this panel renders the structured result (status, limits in MPa / SG / ppg, governing
limits, warnings, assumptions, a window chart and the wall stress profile). "Save case to well" stores an immutable
case in the shared calculation history, bound to the selected well; Calc History can re-check it later.
"""
from __future__ import annotations

import math
from typing import Any, Dict, Optional

from PySide6.QtGui import QDoubleValidator
from PySide6.QtWidgets import (
    QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from core import wellbore_stability as ws

STATE_STYLES = {
    "success": "background:#e8f6ec; border:1px solid #9fd3ad;",
    "warnings": "background:#fff6e0; border:1px solid #e8cf8f;",
    "missing": "background:#eef1f5; border:1px solid #c5ccd6;",
    "invalid": "background:#fde8e8; border:1px solid #e8a3a3;",
}
LIMIT_ROWS = (
    ("Pore pressure (kick limit)", "pore_pressure"),
    ("Shear collapse (breakout initiation)", "collapse"),
    ("Window lower bound", "window_lower"),
    ("Window upper bound", "window_upper"),
    ("Tensile fracture initiation", "tensile_initiation"),
    ("Shmin (loss / propagation)", "shmin"),
)


def sg_to_ppg(sg: float) -> float:
    from core.unit_manager import UnitManager

    return float(UnitManager.convert(sg, "density", "sg", "ppg"))


def mpa_to_psi(mpa: float) -> float:
    from core.unit_manager import UnitManager

    return float(UnitManager.convert(mpa, "pressure", "mpa", "psi"))


class WellboreStabilityPanel(QWidget):
    def __init__(self, db=None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("wellboreStabilityPanel")
        self.db = db
        self.current_well_id: Optional[int] = None
        self.current_well_name = ""
        self.result = None
        self.saved_case: Optional[Dict[str, Any]] = None
        self.edits: Dict[str, QLineEdit] = {}
        self._build()

    # ------------------------------------------------------------------------------------------- layout
    def _build(self) -> None:
        root = QVBoxLayout(self)
        self.method_label = QLabel(ws.LABEL)
        self.method_label.setWordWrap(True)
        self.method_label.setObjectName("wsMethodLabel")
        root.addWidget(self.method_label)
        body = QHBoxLayout()
        root.addLayout(body, 1)

        left = QVBoxLayout()
        body.addLayout(left, 0)
        form_box = QGroupBox("Inputs at one depth (total stresses)")
        form = QFormLayout(form_box)
        validator = QDoubleValidator(self)
        validator.setNotation(QDoubleValidator.StandardNotation)
        for key, label, unit in ws.INPUT_FIELDS + ws.OPTIONAL_FIELDS:
            edit = QLineEdit()
            edit.setObjectName(f"ws:{key}")
            edit.setValidator(validator)
            edit.setPlaceholderText("required" if (key, label, unit) in ws.INPUT_FIELDS else "optional")
            edit.returnPressed.connect(self.evaluate)
            self.edits[key] = edit
            form.addRow(f"{label} ({unit})", edit)
        left.addWidget(form_box)
        buttons = QHBoxLayout()
        self.evaluate_btn = QPushButton("Evaluate window")
        self.evaluate_btn.setObjectName("wsEvaluate")
        self.evaluate_btn.clicked.connect(self.evaluate)
        self.save_btn = QPushButton("Save case to well…")
        self.save_btn.setObjectName("wsSave")
        self.save_btn.setToolTip("Store inputs and results as an immutable case of the selected well (Calc History).")
        self.save_btn.clicked.connect(self._save_clicked)
        self.save_btn.setEnabled(False)
        self.clear_btn = QPushButton("Clear")
        self.clear_btn.clicked.connect(self.clear_inputs)
        for b in (self.evaluate_btn, self.save_btn, self.clear_btn):
            buttons.addWidget(b)
        left.addLayout(buttons)
        left.addStretch(1)

        right = QVBoxLayout()
        body.addLayout(right, 1)
        self.status = QLabel("Enter the inputs and press Evaluate window.")
        self.status.setObjectName("wsStatus")
        self.status.setWordWrap(True)
        self.state = "missing"
        self.status.setStyleSheet(STATE_STYLES["missing"] + " padding:4px;")
        right.addWidget(self.status)
        self.table = QTableWidget(len(LIMIT_ROWS), 5)
        self.table.setObjectName("wsLimits")
        self.table.setHorizontalHeaderLabels(["Limit", "MPa", "psi", "SG", "ppg"])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for row, (label, _key) in enumerate(LIMIT_ROWS):
            self.table.setItem(row, 0, QTableWidgetItem(label))
        right.addWidget(self.table)
        self.governing = QLabel("")
        self.governing.setWordWrap(True)
        right.addWidget(self.governing)
        self.notes = QLabel("")
        self.notes.setObjectName("wsNotes")
        self.notes.setWordWrap(True)
        right.addWidget(self.notes)
        self.canvas = None
        self.figure = None
        try:
            from matplotlib.figure import Figure

            from core.matplotlib_widgets import select_figure_canvas

            canvas_cls, _interactive = select_figure_canvas()
            if canvas_cls is not None:
                self.figure = Figure(figsize=(6.0, 3.4), dpi=90)
                self.canvas = canvas_cls(self.figure)
                self.canvas.setMinimumHeight(220)
                right.addWidget(self.canvas, 1)
        except ImportError:                    # silent-ok: the chart is optional; the table carries every value
            self.figure = None
        self.chart_note = QLabel("" if self.canvas is not None else "Chart unavailable (matplotlib not installed).")
        right.addWidget(self.chart_note)

    # ------------------------------------------------------------------------------------------- context
    def set_current_well(self, well_id: Optional[int], name: str = "") -> None:
        """A different well invalidates the shown result (it was evaluated for the previous well)."""
        changed = well_id != self.current_well_id
        self.current_well_id, self.current_well_name = well_id, name or ""
        if changed and self.result is not None:
            self.result = None
            self.saved_case = None
            self._clear_outputs()
            self._set_state("missing", "The selected well changed: evaluate again before saving a case.")
        self._update_save_enabled()

    def _update_save_enabled(self) -> None:
        self.save_btn.setEnabled(bool(self.result is not None and self.result.success and self.current_well_id
                                      and self.db is not None))
        if self.result is not None and self.result.success and not self.current_well_id:
            self.save_btn.setToolTip("Select a well first: a case belongs to one well.")

    # ------------------------------------------------------------------------------------------- actions
    def form_values(self) -> Dict[str, Any]:
        """Raw text per field; '' stays '' (missing), commas are accepted as decimal separators."""
        out: Dict[str, Any] = {}
        for key, edit in self.edits.items():
            text = edit.text().strip().replace(",", ".")
            out[key] = text
        return out

    def set_values(self, values: Dict[str, Any]) -> None:
        for key, value in values.items():
            if key in self.edits:
                self.edits[key].setText("" if value is None else f"{value:g}" if isinstance(value, float)
                                        else str(value))

    def clear_inputs(self) -> None:
        for edit in self.edits.values():
            edit.clear()
        self.result = None
        self._clear_outputs()
        self._set_state("missing", "Enter the inputs and press Evaluate window.")
        self._update_save_enabled()

    def evaluate(self):
        self.saved_case = None
        self.result = ws.evaluate(self.form_values())
        self._render()
        self._update_save_enabled()
        return self.result

    def _save_clicked(self, _checked: bool = False) -> None:
        name, accepted = QInputDialog.getText(self, "Save wellbore stability case", "Case name:",
                                              text=f"MW window {self.current_well_name}".strip())
        if accepted and name.strip():
            self.save_case(name.strip())

    def save_case(self, name: str) -> Optional[Dict[str, Any]]:
        if self.result is None or not self.result.success or not self.current_well_id or self.db is None:
            return None
        from core.selection_manager import SelectionManager

        wellbore = SelectionManager().wellbore_for(self.current_well_id)
        try:
            self.saved_case = ws.save_case(self.db, self.result, name=name, well_id=self.current_well_id,
                                           wellbore_id=wellbore)
        except (ValueError, PermissionError) as exc:
            self._set_state("invalid", f"Not saved: {exc}")
            return None
        self.status.setText(self.status.text() + f"\nSaved as case #{self.saved_case['id']} of "
                            f"{self.current_well_name or 'well ' + str(self.current_well_id)} (Calc History).")
        return self.saved_case

    # ------------------------------------------------------------------------------------------- rendering
    def _set_state(self, state: str, text: str) -> None:
        self.state = state
        self.status.setText(text)
        self.status.setStyleSheet(STATE_STYLES[state] + " padding:4px;")

    def _clear_outputs(self) -> None:
        for row in range(self.table.rowCount()):
            for col in range(1, 5):
                self.table.setItem(row, col, QTableWidgetItem(""))
        self.governing.setText("")
        self.notes.setText("")
        if self.figure is not None:
            self.figure.clear()
            self.canvas.draw()

    def _render(self) -> None:
        r = self.result
        self._clear_outputs()
        if not r.success:
            if r.validation_status == "missing_input":
                field = r.error.split(":", 1)[1].strip()
                label = next((lab for key, lab, _u in ws.INPUT_FIELDS if key == field), field)
                self._set_state("missing", f"MISSING INPUT — {label}. Nothing is assumed for a missing value.")
                self.edits[field].setFocus()
            else:
                self._set_state("invalid", f"INVALID INPUT — {r.error.split(':', 1)[1].strip()}")
            return
        v = r.values
        for row, (_label, key) in enumerate(LIMIT_ROWS):
            mpa, sg = v.get(f"{key}_mpa"), v.get(f"{key}_sg")
            cells = ["—", "—", "—", "—"]
            if mpa is not None:
                cells = [f"{mpa:.2f}", f"{mpa_to_psi(mpa):.0f}", f"{sg:.3f}", f"{sg_to_ppg(sg):.2f}"]
            elif key == "collapse":
                cells = [v.get("collapse_basis", "—")] + ["—"] * 3
            for col, text in enumerate(cells, 1):
                self.table.setItem(row, col, QTableWidgetItem(text))
        heading = "WINDOW OPEN" if v["window_open"] else "NO WINDOW"
        state = "warnings" if r.warnings else "success"
        lines = [f"{heading} — SCREENING result ({ws.METHOD_VERSION})."]
        if v.get("window_lower_sg") is not None and v["window_open"]:
            lines.append(f"Mud weight between {v['window_lower_sg']:.3f} and {v['window_upper_sg']:.3f} SG "
                         f"({sg_to_ppg(v['window_lower_sg']):.2f}–{sg_to_ppg(v['window_upper_sg']):.2f} ppg).")
        if "mud_weight_check" in v:
            lines.append(f"Planned {v['mud_weight_sg']:g} SG: {v['mud_weight_check']}.")
        self._set_state(state, "\n".join(lines))
        self.governing.setText(f"Lower bound governed by: {v['lower_governed_by']}.  Upper bound governed by: "
                               f"{v['upper_governed_by']}.  Stress regime: {v['stress_regime']}.")
        notes = [f"⚠ {w}" for w in r.warnings] + [f"• {a}" for a in r.assumptions]
        self.notes.setText("\n".join(notes))
        self._draw_chart()

    def _draw_chart(self) -> None:
        if self.figure is None or self.result is None or not self.result.success:
            return
        v = self.result.values
        fig = self.figure
        fig.clear()
        ax1, ax2 = fig.add_subplot(1, 2, 1), fig.add_subplot(1, 2, 2)
        pp, upper = v["pore_pressure_sg"], v["window_upper_sg"]
        lower = v["window_lower_sg"] if v["window_lower_sg"] is not None else upper
        top = max(v["tensile_initiation_sg"], v["shmin_sg"], v.get("mud_weight_sg") or 0.0, lower) * 1.1
        ax1.barh([0], [pp], color="#d9534f", label="kick")
        if lower > pp:
            ax1.barh([0], [lower - pp], left=[pp], color="#f0ad4e", label="breakout")
        if v["window_open"]:
            ax1.barh([0], [upper - lower], left=[lower], color="#5cb85c", label="window")
        ax1.barh([0], [top - max(upper, lower)], left=[max(upper, lower)], color="#5bc0de", label="losses")
        if v.get("mud_weight_sg") is not None:
            ax1.axvline(v["mud_weight_sg"], color="black", linestyle="--", label="planned MW")
        ax1.set_xlim(0, top)
        ax1.set_yticks([])
        ax1.set_xlabel("EMW (SG)")
        ax1.set_title("Mud-weight window", fontsize=9)
        ax1.legend(fontsize=7, loc="upper left")
        pw = v.get("mud_weight_mpa") or v.get("window_lower_mpa") or v["pore_pressure_mpa"]
        profile = ws.hoop_profile(self.result.metadata["inputs"], pw, steps=72)
        ax2.plot([p[0] for p in profile], [p[1] for p in profile], label="hoop σθ'")
        ax2.plot([p[0] for p in profile], [p[2] for p in profile], label="axial σz'")
        ax2.axhline(pw - v["pore_pressure_mpa"], color="grey", linestyle=":", label="radial σr'")
        ax2.set_xlabel("θ from SHmax (deg)")
        ax2.set_ylabel("effective stress (MPa)")
        ax2.set_title(f"Wall stresses at Pw = {pw:.1f} MPa", fontsize=9)
        ax2.legend(fontsize=7)
        if not math.isfinite(top):
            return
        fig.tight_layout()
        self.canvas.draw()
