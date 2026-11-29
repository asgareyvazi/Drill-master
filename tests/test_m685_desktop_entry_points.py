"""M685: desktop application audit - the real MainWindow (Linux offscreen Qt, SYNTHETIC database) builds every top
tab, and every user-facing entry point added or changed in M601-M700 is reachable by objectName from it:

* M655-M664 WITSML pilot: survey revision panel > "Import from WITSML (read-only pilot)..." (``surveyWitsmlImport``);
* M665-M674 W14 v2: Procedures tab > "Revisioned program (v2)..." (``w14ProgramButton``) and the legacy status
  tooltip that says the typed status is NOT a workflow approval;
* M676-M678 sweep: Calc History tab > "Re-check all records..." (``historyIntegritySweep``) and
  "Export sweep..." (``historySweepExport``, disabled until a sweep ran);
* M617 / M627 W13 calculators: Eng. Calc tab > "Surge/Swab HB (open-end)" and "HB Annulus eccentric (laminar)"
  (matched by text inside ``engineering_calc_tab``; these buttons have no objectName);
* M680 KA evidence quality: the Documents tab hosts the Knowledge Assistant whose diagnostics carry the row.

Not Windows or desktop acceptance (P17).
"""
from __future__ import annotations

from test_m70_selection_audit import _pump, window  # noqa: F401  (module fixture reused)


def test_every_tab_builds_and_the_m601_m700_entry_points_are_reachable(window):  # noqa: F811
    from PySide6.QtWidgets import QPushButton

    win, _db, ids = window
    win.navigate_to({"type": "well", "id": ids["alpha"]})
    _pump(0.4)
    titles = [win.tab_widget.tabText(i) for i in range(win.tab_widget.count())]
    assert len(titles) >= 15 and len(set(titles)) == len(titles)
    for i in range(win.tab_widget.count()):
        assert win.tab_widget.widget(i) is not None, titles[i]
    print("M685 top tabs:", " | ".join(titles))

    def button(name):
        found = win.findChild(QPushButton, name)
        assert found is not None, name
        return found

    assert "WITSML" in button("surveyWitsmlImport").text()
    assert button("w14ProgramButton").text().startswith("Revisioned program")
    assert "NOT a workflow approval" in win.procedure_widget.editor_page.status_combo.toolTip()
    assert button("historyIntegritySweep").text() == "Re-check all records of this well"
    assert not button("historySweepExport").isEnabled()
    from tabs import knowledge_assistant

    assert "Evidence quality" in open(knowledge_assistant.__file__, encoding="utf-8").read()
    assert win.documents_tab is not None
    calc_texts = [b.text() for b in win.engineering_calc_tab.findChildren(QPushButton)]
    for label in ("Surge/Swab HB (open-end)", "HB Annulus eccentric (laminar)"):
        assert sum(label in t for t in calc_texts) == 1, label
