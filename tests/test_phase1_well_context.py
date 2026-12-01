"""Phase 1: well context in every main tab, and no modal prompt when a tab is merely opened.

* the shared well-context bar (``ui.well_context_bar``) names the selected well above EVERY top-level tab, states
  what a non-well-specific tab applies to, and shows an explicit empty state when no well is selected;
* Daily Report on a well without sections no longer asks a modal question when the tab is opened; it shows the state
  inline with an explicit "Create section…" action (found by ``tools/dev/launch_probe.py``: the modal blocked the
  unattended launch and interrupts a user who only navigates).

Real MainWindow, offscreen, SYNTHETIC file database (Linux offscreen; not Windows desktop acceptance).
"""
from __future__ import annotations

import pytest

from test_m70_selection_audit import _pump, window  # noqa: F401  (module fixture reused)
from ui import well_context_bar as wcb


# ------------------------------------------------------------------------------------------------ pure rules
def test_bar_text_names_the_well_path():
    assert wcb.context_bar_text("Co › Proj › W-1", has_well=True) == "Well context: Co › Proj › W-1"
    assert wcb.context_bar_state(has_well=True) == "well"


def test_bar_without_a_well_is_an_explicit_empty_state():
    assert wcb.context_bar_text(None, has_well=False) == wcb.NO_WELL_TEXT
    assert "Project tree" in wcb.NO_WELL_TEXT
    assert wcb.context_bar_state(has_well=False) == "empty"


def test_global_tab_says_what_it_applies_to_and_still_shows_the_selection():
    text = wcb.context_bar_text("Co › W-1", has_well=True, global_note="Reference data — applies to every well")
    assert text.startswith("Reference data — applies to every well") and "Selected: Co › W-1" in text
    assert wcb.context_bar_text(None, has_well=False, global_note="Home") == "Home"
    assert wcb.context_bar_state(has_well=True, global_note="Home") == "global"


def test_a_selected_well_without_a_path_is_refused_not_blanked():
    with pytest.raises(ValueError):
        wcb.context_bar_text("", has_well=True)


# ------------------------------------------------------------------------------------------------ real MainWindow
def test_every_main_tab_shows_the_selected_well(window):  # noqa: F811
    win, db, ids = window
    win.navigate_to({"type": "well", "id": ids["alpha"]})
    _pump(0.4)
    bar = win.well_context_bar
    tabs = win.tab_widget
    assert tabs.count() >= 20
    global_tabs = {win.home_tab, win.reference_tab}
    for index in range(tabs.count()):
        tabs.setCurrentIndex(index)
        _pump(0.05)
        title = tabs.tabText(index)
        assert bar.isVisible(), title
        assert "SYN-ALPHA-01" in bar.label.text(), (title, bar.label.text())
        expected = "global" if tabs.widget(index) in global_tabs else "well"
        assert bar.state == expected, (title, bar.state)


def test_switching_wells_updates_the_bar_and_never_keeps_the_old_well(window):  # noqa: F811
    win, db, ids = window
    win.tab_widget.setCurrentWidget(win.calculation_history_tab)
    win.navigate_to({"type": "well", "id": ids["alpha"]})
    _pump(0.3)
    assert "SYN-ALPHA-01" in win.well_context_bar.label.text()
    win.navigate_to({"type": "well", "id": ids["twin_1"]})
    win.tab_widget.setCurrentWidget(win.calculation_history_tab)
    _pump(0.3)
    text = win.well_context_bar.label.text()
    assert "SYN-TWIN" in text and "SYN-ALPHA-01" not in text


def test_cleared_selection_shows_the_empty_state(window):  # noqa: F811
    win, db, ids = window
    win.navigate_to({"type": "well", "id": ids["alpha"]})
    _pump(0.3)
    win.tab_widget.setCurrentWidget(win.calculation_history_tab)
    win.sel_manager.clear()
    _pump(0.3)
    assert win.well_context_bar.state == "empty"
    assert win.well_context_bar.label.text() == wcb.NO_WELL_TEXT


def test_the_bar_does_not_widen_the_window(window):  # noqa: F811
    win, db, ids = window
    win.navigate_to({"type": "well", "id": ids["alpha"]})
    _pump(0.3)
    bar = win.well_context_bar
    bar.label.setText("X" * 600)              # a very long path must wrap, not set a minimum width
    _pump(0.05)
    assert bar.minimumSizeHint().width() < 400


def test_daily_report_on_a_well_without_sections_asks_nothing_modal(window, monkeypatch):  # noqa: F811
    from PySide6.QtWidgets import QMessageBox

    from core.database import Section, Well

    win, db, ids = window
    with db.session_scope() as session:
        alpha = session.get(Well, ids["alpha"])
        well = Well(name="SYN-NO-SECTION", code="SYN-NS", project_id=alpha.project_id)
        session.add(well)
        session.flush()
        well_id = well.id
        assert session.query(Section).filter(Section.well_id == well_id).count() == 0
    asked = []
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: asked.append(a) or QMessageBox.No))
    win.navigate_to({"type": "well", "id": well_id})
    win.tab_widget.setCurrentWidget(win.daily_report_tab)
    _pump(0.4)
    tab = win.daily_report_tab
    assert asked == []                                          # no modal on tab open
    assert tab.create_section_btn.isVisibleTo(win) and tab.create_section_btn.isEnabled()
    assert not tab.create_report_btn.isEnabled()                # a report needs a section first
    assert "SYN-NO-SECTION" in win.well_context_bar.label.text()
    # the explicit action opens the New Section dialog for THIS well
    from dialogs import hierarchy_dialogs

    opened = []

    class _Dialog:
        def __init__(self, db_manager, parent, wid):
            opened.append(wid)

        def exec(self):
            return 0                                            # the user cancels: nothing changes

    monkeypatch.setattr(hierarchy_dialogs, "NewSectionDialog", _Dialog)
    tab.create_section_btn.click()
    assert opened == [well_id]
    assert tab.create_section_btn.isVisibleTo(win) and not tab.create_report_btn.isEnabled()
    # a well WITH a section hides the action again
    win.navigate_to({"type": "well", "id": ids["alpha"]})
    win.tab_widget.setCurrentWidget(win.daily_report_tab)
    _pump(0.4)
    assert not tab.create_section_btn.isVisibleTo(win)


# ------------------------------------------------------------------------------------------------ stale well pickers
@pytest.mark.parametrize("tab_attr", ["planning_widget", "equipment_widget", "trajectory_widget"])
def test_tab_well_picker_follows_a_well_created_after_start(window, tab_attr):  # noqa: F811
    """Defect found by the launch probe: the tab's own Well combo was filled once at start-up; selecting a well
    created later left the combo on the PREVIOUS well while the tab loaded the new one."""
    from core.database import Well

    win, db, ids = window
    win.navigate_to({"type": "well", "id": ids["alpha"]})
    tab = getattr(win, tab_attr)
    win.tab_widget.setCurrentWidget(tab)
    _pump(0.3)
    with db.session_scope() as session:
        alpha = session.get(Well, ids["alpha"])
        well = Well(name=f"SYN-LATE-{tab_attr}", code=f"SYN-L-{tab_attr[:4]}", project_id=alpha.project_id)
        session.add(well)
        session.flush()
        late_id = well.id
    win.navigate_to({"type": "well", "id": late_id})
    win.tab_widget.setCurrentWidget(tab)
    _pump(0.4)
    assert tab.well_combo.currentData() == late_id, (tab_attr, tab.well_combo.currentText())
    assert f"SYN-LATE-{tab_attr}" in tab.well_combo.currentText()
