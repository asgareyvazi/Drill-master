"""Phase 9 GUI journey: Planning › Wellbore Stability in the real MainWindow (offscreen, SYNTHETIC database).

Select a well → open Planning › Wellbore Stability → an empty field is MISSING (nothing assumed) → enter inputs →
evaluate → the limits table / status / chart show the engine result → save the case to the selected well → the case
appears in Calc History for that well and its re-check is MATCH → re-run saved as a linked case → switching wells
invalidates the shown result. Linux offscreen Qt (not Windows desktop acceptance).
"""
from __future__ import annotations

import pytest

from test_m70_selection_audit import _pump, window  # noqa: F401  (module fixture reused)

INPUTS = {"tvd_m": "3000", "sv_mpa": "69", "shmax_mpa": "60", "shmin_mpa": "48", "pp_mpa": "30", "ucs_mpa": "40",
          "friction_angle_deg": "30", "tensile_mpa": "5", "poisson": "0.25", "mud_weight_sg": "1,45"}


def _open_panel(win, well_id):
    win.navigate_to({"type": "well", "id": well_id})
    win.tab_widget.setCurrentWidget(win.planning_widget)
    _pump(0.3)
    planning = win.planning_widget
    panel = planning.wellbore_stability_tab
    planning.tab_widget.setCurrentWidget(panel)
    _pump(0.1)
    return panel


def test_wellbore_stability_journey(window):  # noqa: F811
    from core import calculation_history as ch
    from core import wellbore_stability as ws

    win, db, ids = window
    panel = _open_panel(win, ids["alpha"])
    assert panel.isVisible() and panel.current_well_id == ids["alpha"]
    assert "SYN-ALPHA-01" in win.well_context_bar.label.text()
    assert "SCREENING" in panel.method_label.text()

    # a missing field: explicit state, nothing evaluated, no save
    for key, text in INPUTS.items():
        panel.edits[key].setText(text)
    panel.edits["ucs_mpa"].clear()
    panel.evaluate_btn.click()
    assert panel.state == "missing" and "Unconfined compressive strength" in panel.status.text()
    assert not panel.save_btn.isEnabled()

    # complete inputs (a comma decimal is accepted): the engine's numbers on screen
    panel.edits["ucs_mpa"].setText("40")
    panel.evaluate_btn.click()
    _pump(0.05)
    assert panel.result.success and panel.state == "success", panel.status.text()
    assert "WINDOW OPEN" in panel.status.text() and "1.292 and 1.632 SG" in panel.status.text()
    assert "inside the window" in panel.status.text()
    rows = {panel.table.item(r, 0).text(): [panel.table.item(r, c).text() for c in range(1, 5)]
            for r in range(panel.table.rowCount())}
    assert rows["Shear collapse (breakout initiation)"][0] == "38.00"
    assert rows["Shear collapse (breakout initiation)"][2] == "1.292"
    assert rows["Tensile fracture initiation"][0] == "59.00"
    assert rows["Window upper bound"][3] == f"{48 / 29.41995 * 8.34540445:.2f}"     # SG -> ppg (UnitManager)
    assert "Shmin (loss / propagation)" in panel.governing.text()
    if panel.figure is not None:
        assert len(panel.figure.axes) == 2

    # save to the selected well -> Calc History -> re-check MATCH -> linked re-run
    case = panel.save_case("SYN window 3000 m")
    assert case is not None and case["well_id"] == ids["alpha"] and case["method"] == ws.METHOD_ID
    assert "Saved as case #" in panel.status.text()
    entries = [e for e in ch.load_history(db, well_id=ids["alpha"]) if e.method == ws.METHOD_ID]
    assert len(entries) == 1 and entries[0].name == "SYN window 3000 m" and "SCREENING" in entries[0].scope
    outcome = ch.recalculate_entry(entries[0], db=db)
    assert outcome["status"] == "MATCH" and outcome["method_matches"] is True
    rerun = ch.save_recalculation(db, entries[0], outcome)
    assert rerun["method"] == ws.METHOD_ID and rerun["method_version"] == ws.METHOD_VERSION
    assert rerun["name"] == "SYN window 3000 m (re-run)" and rerun["well_id"] == ids["alpha"]
    assert rerun["id"] != case["id"]                          # a new immutable case; the original is unchanged
    reruns = [e for e in ch.load_history(db, well_id=ids["alpha"]) if e.method == ws.METHOD_ID]
    assert len(reruns) == 2 and any("re-run" in e.name for e in reruns)

    # another well: the shown result was for alpha, so it is cleared and cannot be saved under twin_1
    panel = _open_panel(win, ids["twin_1"])
    assert panel.current_well_id == ids["twin_1"]
    assert panel.result is None and not panel.save_btn.isEnabled()
    assert "evaluate again" in panel.status.text()
    assert panel.edits["tvd_m"].text() == "3000"          # inputs are kept for convenience; the result is not


def test_invalid_input_state_and_no_save_without_a_well(window):  # noqa: F811
    win, db, ids = window
    panel = _open_panel(win, ids["alpha"])
    for key, text in INPUTS.items():
        panel.edits[key].setText(text)
    panel.edits["shmax_mpa"].setText("40")                 # below Shmin
    panel.evaluate_btn.click()
    assert panel.state == "invalid" and "SHmax" in panel.status.text() and not panel.save_btn.isEnabled()
    panel.edits["shmax_mpa"].setText("60")
    panel.evaluate_btn.click()
    assert panel.save_btn.isEnabled()
    panel.set_current_well(None)
    assert not panel.save_btn.isEnabled()
    assert panel.save_case("nope") is None


@pytest.mark.parametrize("missing", ["tvd_m", "poisson"])
def test_each_missing_field_is_named(window, missing):  # noqa: F811
    win, db, ids = window
    panel = _open_panel(win, ids["alpha"])
    for key, text in INPUTS.items():
        panel.edits[key].setText(text)
    panel.edits[missing].clear()
    panel.evaluate()
    assert panel.state == "missing" and panel.result.validation_status == "missing_input"


PASTE = ("TVD\tSv\tSHmax\tShmin\tPp\tUCS\tphi\tT0\tnu\tMW\n"
         "3000\t69\t60\t48\t30\t40\t30\t5\t0,25\t1,45\n"
         "3500\t69\t60\t48\t30\t40\t30\t5\t0,25\t1,45\n")


def test_depth_profile_journey(window):  # noqa: F811
    from core import calculation_history as ch
    from core import wellbore_stability as ws

    win, db, ids = window
    panel = _open_panel(win, ids["twin_1"])
    panel.mode_tabs.setCurrentWidget(panel.profile)
    _pump(0.05)
    view = panel.profile
    assert not view.evaluate_btn.isEnabled()                 # no depth yet: nothing to evaluate
    assert view.paste_text(PASTE) == 2                       # header skipped, decimal comma accepted
    view.evaluate_btn.click()
    _pump(0.05)
    assert view.result.success, view.status.text()
    text = view.status.text()
    assert "2 of 2 depth(s) evaluated" in text and "Narrowest window at TVD 3500 m" in text
    assert "Planned mud weight at TVD 3500 m: above Shmin" in text
    if view.figure is not None:
        assert len(view.figure.axes) == 1
    case = view.save_case("SYN profile")
    assert case is not None and case["calculator"] == ws.PROFILE_CALCULATOR and case["well_id"] == ids["twin_1"]
    entry = next(e for e in ch.load_history(db, well_id=ids["twin_1"]) if e.name == "SYN profile")
    outcome = ch.recalculate_entry(entry, db=db)
    assert outcome["status"] == "MATCH" and "2 depth(s) repeated" in outcome["detail"]
    rerun = ch.save_recalculation(db, entry, outcome)
    assert rerun["calculator"] == ws.PROFILE_CALCULATOR and rerun["name"] == "SYN profile (re-run)"
    view.table.item(1, 0).setText("")                         # a row without TVD: MISSING, not plotted
    view.evaluate()
    assert "1 of 2 depth(s) evaluated" in view.status.text() and "Row 2: MISSING tvd_m" in view.status.text()
    panel.set_current_well(ids["alpha"], "SYN-ALPHA-01")      # another well invalidates the profile result
    assert view.result is None and not view.save_btn.isEnabled()
