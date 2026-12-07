"""M700: read-only side-by-side comparison of saved M366 hydraulics workflow cases.

The comparison selects immutable calculation cases and verifies each frozen scenario before presenting the stored
inputs and outputs. It never reads current W13 widgets or refreshes operational well records.
"""
from __future__ import annotations

import json
from typing import Any, Dict, Optional

from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel, QPushButton, QTableWidget, QTableWidgetItem,
                               QVBoxLayout)

from core import calculation_cases as cc
from core import hydraulics_workflow as hw


def _walk_payload(data: Dict[str, Any], prefix: str = "") -> Dict[str, Dict[str, Any]]:
    """Flatten case payloads to scalar field records while preserving labels and units."""
    out: Dict[str, Dict[str, Any]] = {}
    for key, raw in (data or {}).items():
        path = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(raw, dict) and "value" in raw:
            value = raw.get("value")
            metadata = {"label": raw.get("label") or key, "unit": raw.get("unit") or "",
                        "unit_declared": "unit" in raw}
            if isinstance(value, dict):
                nested = _walk_payload(value, path)
                out.update(nested)
            elif isinstance(value, list):
                for index, item in enumerate(value):
                    if isinstance(item, (dict, list)):
                        out.update(_walk_payload({str(index): item}, path))
                    else:
                        out[f"{path}.{index}"] = {**metadata, "value": item}
            else:
                out[path] = {**metadata, "value": value}
        elif isinstance(raw, dict):
            out.update(_walk_payload(raw, path))
        elif isinstance(raw, list):
            for index, item in enumerate(raw):
                out.update(_walk_payload({str(index): item}, path) if isinstance(item, (dict, list)) else
                           {f"{path}.{index}": {"label": f"{key}[{index}]", "unit": "", "value": item}})
        else:
            out[path] = {"label": key, "unit": "", "value": raw}
    return out


def _display(value: Any) -> str:
    if value is None:
        return "NOT ENTERED / NOT ASSESSED"
    if isinstance(value, float):
        return f"{value:.12g}"
    if isinstance(value, (dict, list)):
        return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)
    return str(value)


class HydraulicsCaseComparisonDialog(QDialog):
    """Compare two saved M366 cases; every column explicitly identifies its immutable source case."""

    def __init__(self, db, *, well_id: Optional[int] = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Saved hydraulics & hole-cleaning cases — comparison (SCREENING)")
        self.resize(1100, 720)
        self.db, self.well_id = db, well_id
        self.case_rows = cc.list_cases(db, calculator=hw.CALCULATOR, well_id=well_id)
        self.comparison_result: Optional[Dict[str, Any]] = None

        layout = QVBoxLayout(self)
        self.notice = QLabel(
            "Read-only comparison of saved pressure-budget, sensitivity, plan-vs-actual and CCI cases. "
            "Each frozen snapshot is checked before display. Numeric-only input snapshots show W13/M366 field units "
            "as display metadata (no conversion); result units come from their stored envelopes. Deltas require matching "
            "explicit result units. No current well data is refreshed; this is not an engineering approval or a "
            "recommendation.")
        self.notice.setWordWrap(True)
        layout.addWidget(self.notice)

        selectors = QHBoxLayout()
        self.case_a_combo = QComboBox()
        self.case_b_combo = QComboBox()
        for combo in (self.case_a_combo, self.case_b_combo):
            combo.setMinimumContentsLength(46)
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            self._populate(combo)
        selectors.addWidget(QLabel("Saved case A:"))
        selectors.addWidget(self.case_a_combo, 1)
        selectors.addWidget(QLabel("Saved case B:"))
        selectors.addWidget(self.case_b_combo, 1)
        self.compare_btn = QPushButton("Compare saved cases")
        self.compare_btn.setEnabled(len(self.case_rows) >= 2)
        self.compare_btn.clicked.connect(self.compare)
        selectors.addWidget(self.compare_btn)
        layout.addLayout(selectors)

        self.summary = QLabel(f"{len(self.case_rows)} saved M366 case(s) available. Select two distinct cases.")
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Section", "Field", "A — saved value", "B — saved value",
                                              "Δ B − A", "Unit / state"])
        self.table.setSortingEnabled(False)
        layout.addWidget(self.table, 1)

    def _populate(self, combo: QComboBox) -> None:
        for row in self.case_rows:
            created = (row.get("created_at") or "")[:19].replace("T", " ")
            well = f"well {row.get('well_id')}" if row.get("well_id") is not None else "no well linked"
            bore = (f"wellbore {row['wellbore_id']}" if row.get("wellbore_id") is not None else
                    "wellbore not recorded")
            version = row.get("method_version") or "unversioned"
            combo.addItem(f"#{row['id']} — {row['name']} — {well} / {bore} — {version} — {created}", row["id"])
        if combo.count() > 1 and combo is self.case_b_combo:
            combo.setCurrentIndex(1)

    def compare(self) -> Optional[Dict[str, Any]]:
        self.table.setRowCount(0)
        self.comparison_result = None
        case_a_id, case_b_id = self.case_a_combo.currentData(), self.case_b_combo.currentData()
        if case_a_id is None or case_b_id is None:
            self.summary.setText("Not compared: two saved cases are required.")
            return None
        try:
            outcome = hw.compare_saved_cases(self.db, int(case_a_id), int(case_b_id))
        except (LookupError, ValueError) as exc:
            self.summary.setText(f"Not compared: {exc}")
            return None
        self.comparison_result = outcome
        checks = outcome["checks"]
        check_text = " | ".join(f"case #{case['id']}: {check['status']} — {check['detail']}"
                                for case, check in zip(outcome["cases"], checks, strict=True))
        if outcome["status"] != "COMPARABLE":
            self.summary.setText(f"{outcome['status']}. {outcome['detail']} {check_text}")
            return outcome

        a, b = outcome["cases"]
        notes = [outcome["detail"], check_text]
        if not outcome["same_well"]:
            notes.append(f"Wells differ (A={a.get('well_id')!r}, B={b.get('well_id')!r}); values are not normalized "
                         "between wells.")
        if not outcome["same_wellbore"]:
            notes.append(f"Wellbores differ or are not recorded (A={a.get('wellbore_id')!r}, "
                         f"B={b.get('wellbore_id')!r}); scope is not normalized.")
        if not outcome["same_version"]:
            notes.append("Method versions differ; version-specific changes may contribute to output differences.")
        notes.append("All values below are the recorded case payloads; Δ is shown only for numeric fields with matching "
                     "units. No preferred or safer case is inferred.")
        self.summary.setText("\n".join(notes))
        self._fill(a, b)
        return outcome

    def _fill(self, a: Dict[str, Any], b: Dict[str, Any]) -> None:
        for section in ("inputs", "results"):
            left = _walk_payload(a.get(section) or {})
            right = _walk_payload(b.get(section) or {})
            for path in sorted(set(left) | set(right)):
                la, rb = left.get(path), right.get(path)
                va = la.get("value") if la else None
                vb = rb.get("value") if rb else None
                unit_a_declared = bool(la and la.get("unit_declared"))
                unit_b_declared = bool(rb and rb.get("unit_declared"))
                unit_a = la.get("unit", "") if la else ""
                unit_b = rb.get("unit", "") if rb else ""
                if section == "inputs" and la is not None and not unit_a_declared:
                    unit_a = hw.snapshot_input_unit(path) or unit_a
                if section == "inputs" and rb is not None and not unit_b_declared:
                    unit_b = hw.snapshot_input_unit(path) or unit_b
                if la is None:
                    unit = f"A not recorded; B: {unit_b or 'unit not declared'}"
                elif rb is None:
                    unit = f"B not recorded; A: {unit_a or 'unit not declared'}"
                elif unit_a != unit_b or unit_a_declared != unit_b_declared:
                    unit = f"UNIT MISMATCH: {unit_a or '(none)'} vs {unit_b or '(none)'}"
                elif unit_a_declared and not unit_a:
                    unit = "explicitly unitless"
                elif section == "inputs" and not unit_a_declared and unit_a:
                    source = "M366 option" if path.startswith("snapshot.options.") else "W13 page field"
                    unit = f"{unit_a} ({source} definition; not stored in the numeric snapshot)"
                else:
                    unit = unit_a or "not declared"
                delta = "—"
                if (section == "results" and la is not None and rb is not None and unit_a == unit_b and
                        unit_a_declared and unit_b_declared and
                        isinstance(va, (int, float)) and not isinstance(va, bool) and
                        isinstance(vb, (int, float)) and not isinstance(vb, bool)):
                    delta = f"{vb - va:.12g}"
                row = self.table.rowCount()
                self.table.insertRow(row)
                label = (la or rb or {}).get("label") or path
                for column, value in enumerate((section.upper(), label, _display(va), _display(vb), delta, unit)):
                    item = QTableWidgetItem(str(value))
                    item.setToolTip(f"Field path: {path}\nA: {_display(va)}\nB: {_display(vb)}")
                    self.table.setItem(row, column, item)
