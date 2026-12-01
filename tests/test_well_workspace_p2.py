"""Phase 2: Well Info › Well workspace — the read-only overview of one well, with status and navigation.

Oracle: each test seeds known records (counts written out) and states the expected rows; nothing is derived from
the code under test. The GUI test uses the real MainWindow (offscreen, synthetic database).
"""
from __future__ import annotations

import os

import pytest
from sqlalchemy import text

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from core import survey_revisions as sr  # noqa: E402
from core import well_architecture as wa  # noqa: E402
from core import well_workspace as ww  # noqa: E402
from core.calculation_cases import save_case  # noqa: E402
from test_m70_selection_audit import _pump, window  # noqa: E402,F401  (module fixture reused)
from tests.test_m70_integrity import _open, _seed  # noqa: E402
from tests.test_m74_well_architecture import ARCH  # noqa: E402

J = [{"md": 0.0, "inc": 0.0, "azi": 0.0}, {"md": 300.0, "inc": 0.0, "azi": 0.0},
     {"md": 600.0, "inc": 30.0, "azi": 0.0}]
ORDER = ["sections", "daily_reports", "survey", "architecture", "plans", "calculations", "data_quality", "documents",
         "programs"]


@pytest.fixture
def env(tmp_path, monkeypatch):
    manager = _open(tmp_path / "ws.sqlite", tmp_path, monkeypatch)
    ids = _seed(manager)
    yield manager, ids
    manager.close()


def _by_key(areas):
    return {a.key: a for a in areas}


def test_no_well_gives_no_rows_and_a_prompt(env):
    manager, _ids = env
    assert ww.overview(manager, None) == [] and ww.overview(None, 1) == []
    assert ww.headline([]) == "Select a well to see its workspace."


def test_an_empty_well_is_empty_not_zero_quality(env):
    manager, ids = env
    areas = ww.overview(manager, ids["A"][0])
    assert [a.key for a in areas] == ORDER
    states = {a.key: a.state for a in areas}
    assert states == {**{k: ww.EMPTY for k in ORDER}, "data_quality": ww.OK}
    assert ww.headline(areas) == "Nothing flagged. 8 area(s) empty."
    assert _by_key(areas)["survey"].summary == "No survey stations or revisions."


def test_populated_well_states_summaries_and_targets(env):
    manager, ids = env
    well = ids["A"][0]
    with manager.session_scope() as session:
        q = session.execute
        q(text("INSERT INTO sections(well_id, name) VALUES (:w, '12-1/4'), (:w, '8-1/2')"), {"w": well})
        section = q(text("SELECT MIN(id) FROM sections WHERE well_id=:w"), {"w": well}).scalar()
        for number, day, depth in ((1, "2026-01-02", 1200.0), (2, "2026-01-03", None)):     # #2: depth missing
            q(text("INSERT INTO daily_reports(well_id, section_id, report_date, report_number, status, depth_2400) "
                   "VALUES (:w, :s, :d, :n, 'Draft', :z)"), {"w": well, "s": section, "d": day, "n": number,
                                                            "z": depth})
        for md in (0.0, 300.0, 600.0):
            q(text("INSERT INTO survey_points(well_id, md, inc, azi) VALUES (:w, :m, 0, 0)"), {"w": well, "m": md})
    got = _by_key(ww.overview(manager, well))
    assert got["sections"].state == ww.OK and got["sections"].summary == "2 section(s)"
    assert got["daily_reports"].summary == "2 report(s); latest 2026-01-03"
    assert got["survey"].state == ww.ATTENTION and got["survey"].summary.startswith(
        "3 survey station(s) in daily reports, not yet frozen as a survey revision")
    assert got["data_quality"].state == ww.ATTENTION
    assert got["data_quality"].summary.startswith("1 issue(s), 1 error(s) — Daily report incomplete: 1")

    first = sr.save_revision(manager, well, J, depth_datum="RKB", azimuth_reference="true")
    arch = wa.save_revision(manager, well, ARCH, survey_revision_id=first["id"])
    save_case(manager, calculator="SYN", name="SYN T&D", inputs={"wob": {"label": "WOB", "value": 10.0},
              "extra:survey": {"label": "survey", "value": {"revision_id": first["id"]}}},
              results={"x": {"value": 1.0}}, method="syn.method", method_version="v1", well_id=well)
    got = _by_key(ww.overview(manager, well))
    assert got["survey"].state == ww.OK
    assert got["survey"].summary.startswith("1 revision(s); newest revision 1 (3 stations, true, datum RKB, ")
    assert got["architecture"].state == ww.OK and got["architecture"].summary.startswith(
        f"1 revision(s); newest revision 1: {arch['component_count']} component(s), 0 validation error(s)")
    calc = got["calculations"]
    assert calc.state == ww.OK
    # 3 results: the case, the survey revision and the architecture revision (both are history entries)
    assert calc.summary == "3 result(s); source changed: 0, source missing: 0, current: 2, not linked: 1"

    sr.save_revision(manager, well, J + [{"md": 900.0, "inc": 40.0, "azi": 5.0}], mode="replace",
                     parent_id=first["id"], depth_datum="RKB", azimuth_reference="true")
    got = _by_key(ww.overview(manager, well))
    assert got["calculations"].state == ww.ATTENTION
    assert got["calculations"].summary.startswith("4 result(s); source changed: 2, source missing: 0")
    assert ww.headline(list(got.values())).startswith("Needs review: Stored calculations, Data quality.")
    targets = {k: a.target for k, a in got.items()}
    assert targets == {"sections": "section_data_tab", "daily_reports": "daily_report_tab",
                       "survey": "trajectory_widget", "architecture": "wellbore_schematic_tab",
                       "plans": "trajectory_widget", "calculations": "calculation_history_tab",
                       "data_quality": "data_quality", "documents": "documents_tab",
                       "programs": "procedure_widget"}
    other = _by_key(ww.overview(manager, ids["B"][0]))                 # nothing leaks to another well
    assert all(a.state == ww.EMPTY for k, a in other.items() if k != "data_quality")


def test_well_info_workspace_panel_navigates_in_the_main_window(window):  # noqa: F811
    win, _db, ids = window
    win.navigate_to({"type": "well", "id": ids["alpha"]})
    win.tab_widget.setCurrentWidget(win.well_info_tab)
    _pump(0.3)
    panel = win.well_info_tab.workspace_panel
    assert panel.isVisible() and panel.well_id == ids["alpha"]
    assert panel.table.rowCount() == len(ORDER)
    row = [a.key for a in panel.areas].index("calculations")
    assert panel.table.item(row, 0).text() == "Stored calculations"
    # the fixture stores one calculation case and one directional plan revision for the well (both history)
    assert panel.table.item(row, 2).text() == "2 result(s); source changed: 0, source missing: 0, current: 0, " \
                                              "not linked: 2"
    plans = [a.key for a in panel.areas].index("plans")
    assert panel.table.item(plans, 1).text() == "OK" and panel.table.item(plans, 2).text() == "1 plan revision(s)"
    panel.table.selectRow(row)
    assert panel.open_btn.isEnabled()
    panel.open_btn.click()
    _pump(0.1)
    assert win.tab_widget.currentWidget() is win.calculation_history_tab
    assert win.open_workspace_target("no_such_tab") is False
    win.tab_widget.setCurrentWidget(win.well_info_tab)
    _pump(0.1)
    assert panel.open_row([a.key for a in panel.areas].index("data_quality")) is True
    dialog = win._data_quality_dialog
    assert dialog is not None and dialog.isVisible()
    dialog.close()
    _pump(0.1)


def test_main_window_current_well_follows_every_selection_path(window):  # noqa: F811
    """Regression: after a tree selection MainWindow.current_well stayed None, so Data Quality / Import Review /
    Well Plan answered "Select a well first" while the context bar named the well."""
    from core.selection_manager import SelectionManager

    win, _db, ids = window
    win.navigate_to({"type": "well", "id": ids["twin_1"]})
    _pump(0.2)
    assert SelectionManager().current_well_id == ids["twin_1"]
    assert isinstance(win.current_well, dict) and win.current_well["id"] == ids["twin_1"]
    win.navigate_to({"type": "well", "id": ids["alpha"]})
    _pump(0.2)
    assert win.current_well["id"] == ids["alpha"] and win.current_well["name"] == "SYN-ALPHA-01"
    dialog = win.open_data_quality()                     # no "Select a well first" box: it opens for alpha
    assert dialog is not None and dialog.isVisible()
    dialog.close()
    _pump(0.1)
