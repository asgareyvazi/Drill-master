"""Phase 2: a stored result shows when the source revision it used is no longer the newest (never recalculated).

Oracle: each test builds the revision chain by hand and states the expected state (the revision numbers are
assigned by the database 1, 2, 3 ... per well, so the expected texts are written out, not computed).
"""
from __future__ import annotations

import os

import pytest
from sqlalchemy import text

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from core import calculation_history as ch  # noqa: E402
from core import source_freshness as sf  # noqa: E402
from core import survey_revisions as sr  # noqa: E402
from core import well_architecture as wa  # noqa: E402
from core.calculation_cases import save_case  # noqa: E402
from tests.test_m70_integrity import _open, _seed  # noqa: E402
from tests.test_m74_well_architecture import ARCH  # noqa: E402

J = [{"md": 0.0, "inc": 0.0, "azi": 0.0}, {"md": 300.0, "inc": 0.0, "azi": 0.0},
     {"md": 600.0, "inc": 30.0, "azi": 0.0}]
J2 = J + [{"md": 900.0, "inc": 45.0, "azi": 10.0}]
BRANCH = [{"md": 450.0, "inc": 10.0, "azi": 90.0}, {"md": 700.0, "inc": 25.0, "azi": 95.0}]   # below tie-in


@pytest.fixture
def env(tmp_path, monkeypatch):
    manager = _open(tmp_path / "p2.sqlite", tmp_path, monkeypatch)
    ids = _seed(manager)
    yield manager, ids
    manager.close()


def _survey(manager, well, rows=J, **kw):
    kw.setdefault("depth_datum", "RKB")
    kw.setdefault("azimuth_reference", "true")
    return sr.save_revision(manager, well, rows, **kw)


def _case_using(manager, well, *, survey=None, arch=None, name="SYN case"):
    inputs = {"wob": {"label": "WOB", "value": 10.0}}
    if survey is not None:
        inputs["extra:survey"] = {"label": "survey", "value": {"revision_id": survey}}
    if arch is not None:
        inputs["architecture_revision_id"] = {"label": "architecture", "value": arch}
    return save_case(manager, calculator="SYN", name=name, inputs=inputs, results={"x": {"value": 1.0}},
                     method="syn.method", method_version="v1", well_id=well)


def _entry(manager, key, well):
    return next(e for e in ch.load_history(manager, well_id=well) if e.key == key)


def test_case_on_the_newest_survey_is_current(env):
    manager, ids = env
    well = ids["A"][0]
    rev = _survey(manager, well)
    case = _case_using(manager, well, survey=rev["id"])
    got = sf.assess(manager, _entry(manager, f"calculation_cases:{case['id']}", well))
    assert got.state == sf.CURRENT and got.short == "CURRENT"
    assert got.text == "Uses survey revision 1 (the newest)."


def test_a_correction_of_the_survey_marks_the_case_source_changed_and_changes_nothing(env):
    manager, ids = env
    well = ids["A"][0]
    first = _survey(manager, well)
    case = _case_using(manager, well, survey=first["id"])
    before = _entry(manager, f"calculation_cases:{case['id']}", well)
    _survey(manager, well, J2, mode="replace", parent_id=first["id"])
    entry = _entry(manager, f"calculation_cases:{case['id']}", well)
    got = sf.assess(manager, entry)
    assert got.state == sf.SOURCE_CHANGED and got.short == "SOURCE CHANGED (survey)"
    assert "Uses survey revision 1; 1 newer revision(s) exist, the newest is revision 2 (a correction" in got.text
    assert "NOT recalculated" in got.text
    assert entry.inputs == before.inputs and entry.results == before.results       # nothing rewritten


def test_a_branch_is_reported_as_not_derived_from_the_revision_used(env):
    manager, ids = env
    well = ids["A"][0]
    first = _survey(manager, well)
    second = _survey(manager, well, J2, mode="replace", parent_id=first["id"])
    case = _case_using(manager, well, survey=second["id"])
    _survey(manager, well, BRANCH, mode="branch", parent_id=first["id"], tie_in_md=300.0)
    got = sf.assess(manager, _entry(manager, f"calculation_cases:{case['id']}", well))
    assert got.state == sf.SOURCE_CHANGED
    assert "the newest is revision 3 (on another branch, not derived from the one used)" in got.text


def test_architecture_change_and_survey_current_gives_the_worse_state_with_both_reasons(env):
    manager, ids = env
    well = ids["A"][0]
    survey = _survey(manager, well)
    arch1 = wa.save_revision(manager, well, ARCH, survey_revision_id=survey["id"])
    case = _case_using(manager, well, survey=survey["id"], arch=arch1["id"])
    wa.save_revision(manager, well, ARCH, survey_revision_id=survey["id"], parent_id=arch1["id"])
    got = sf.assess(manager, _entry(manager, f"calculation_cases:{case['id']}", well))
    assert got.state == sf.SOURCE_CHANGED and got.short == "SOURCE CHANGED (architecture)"
    assert [s.state for s in got.sources] == [sf.CURRENT, sf.SOURCE_CHANGED]
    assert got.text.startswith("Uses survey revision 1 (the newest). Uses architecture revision 1; 1 newer")


def test_architecture_revision_itself_follows_its_survey(env):
    manager, ids = env
    well = ids["A"][0]
    first = _survey(manager, well)
    arch = wa.save_revision(manager, well, ARCH, survey_revision_id=first["id"])
    key = f"well_architecture_revisions:{arch['id']}"
    assert sf.assess(manager, _entry(manager, key, well)).state == sf.CURRENT
    _survey(manager, well, J2, mode="replace", parent_id=first["id"])
    assert sf.assess(manager, _entry(manager, key, well)).short == "SOURCE CHANGED (survey)"


def test_a_newer_survey_of_another_wellbore_or_well_does_not_flag_the_case(env):
    manager, ids = env
    well, bore = ids["A"]
    with manager.session_scope() as session:
        session.execute(text("INSERT INTO wellbores(well_id, name, wellbore_type) VALUES (:w, 'SYN-A ST1', "
                             "'sidetrack')"), {"w": well})
        sidetrack = session.execute(text("SELECT id FROM wellbores WHERE name='SYN-A ST1'")).scalar()
    rev = _survey(manager, well, wellbore_id=bore)
    case = _case_using(manager, well, survey=rev["id"])
    _survey(manager, well, J2, wellbore_id=sidetrack)                          # sibling wellbore
    _survey(manager, ids["B"][0], J2)                                          # another well
    got = sf.assess(manager, _entry(manager, f"calculation_cases:{case['id']}", well))
    assert got.state == sf.CURRENT, got.text


def test_typed_inputs_are_not_linked_and_a_missing_revision_is_reported(env):
    manager, ids = env
    well = ids["A"][0]
    typed = _case_using(manager, well)
    ghost = _case_using(manager, well, survey=987654, name="SYN ghost")
    got = sf.assess_many(manager, [_entry(manager, f"calculation_cases:{typed['id']}", well),
                                   _entry(manager, f"calculation_cases:{ghost['id']}", well)])
    typed_state = got[f"calculation_cases:{typed['id']}"]
    assert typed_state.state == sf.NOT_LINKED and "freshness not assessed" in typed_state.text
    ghost_state = got[f"calculation_cases:{ghost['id']}"]
    assert ghost_state.state == sf.SOURCE_MISSING and "id 987654 it used no longer exists" in ghost_state.text
    assert sf.summary(got) == {sf.NOT_LINKED: 1, sf.CURRENT: 0, sf.SOURCE_CHANGED: 0, sf.SOURCE_MISSING: 1}


def test_latest_revision_id_per_well(env):
    manager, ids = env
    well = ids["A"][0]
    assert sf.latest_revision_id(manager, sf.SURVEY, well) is None
    first = _survey(manager, well)
    second = _survey(manager, well, J2, mode="replace", parent_id=first["id"])
    assert sf.latest_revision_id(manager, sf.SURVEY, well) == second["id"]
    assert sf.latest_revision_id(manager, sf.SURVEY, None) is None


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_calc_history_tab_shows_the_sources_column_and_status(env, app):
    from tabs.calculation_history_tab import COLUMNS, CalculationHistoryTab

    manager, ids = env
    well = ids["A"][0]
    first = _survey(manager, well)
    case = _case_using(manager, well, survey=first["id"])
    _survey(manager, well, J2, mode="replace", parent_id=first["id"])
    tab = CalculationHistoryTab(manager)
    try:
        tab.set_well(well)
        assert COLUMNS[-1] == "Sources"
        row = next(i for i, e in enumerate(tab.entries) if e.key == f"calculation_cases:{case['id']}")
        cell = tab.table.item(row, len(COLUMNS) - 1)
        assert cell.text() == "SOURCE CHANGED (survey)" and "newest is revision 2" in cell.toolTip()
        assert "Source changed: 1" in tab.status.text() and "nothing was recalculated" in tab.status.text()
        tab.select_rows([row])
        assert "Sources: Uses survey revision 1; 1 newer revision(s) exist" in tab.statuses_label.text()
    finally:
        tab.deleteLater()
