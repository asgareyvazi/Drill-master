"""Phase 2: a stored result shows when the source revision it used is no longer the newest (never recalculated).

Oracle: each test builds the revision chain by hand and states the expected state (the revision numbers are
assigned by the database 1, 2, 3 ... per well, so the expected texts are written out, not computed).
"""
from __future__ import annotations

import os
from datetime import datetime

import pytest
from sqlalchemy import text

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from core import calculation_history as ch  # noqa: E402
from core import directional_plans as dp  # noqa: E402
from core import source_freshness as sf  # noqa: E402
from core import survey_revisions as sr  # noqa: E402
from core import well_architecture as wa  # noqa: E402
from core import record_identity  # noqa: E402
from core.calculation_cases import save_case  # noqa: E402
from core.database import CalculationSourceLink, DailyReport  # noqa: E402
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
    assert "Uses survey revision 1; 1 newer revision(s) exist, the newest is revision 2." in got.text
    assert "NOT recalculated" in got.text
    assert entry.inputs == before.inputs and entry.results == before.results       # nothing rewritten


def test_a_later_branch_marks_the_pinned_revision_changed_without_loading_its_history(env):
    manager, ids = env
    well = ids["A"][0]
    first = _survey(manager, well)
    second = _survey(manager, well, J2, mode="replace", parent_id=first["id"])
    case = _case_using(manager, well, survey=second["id"])
    _survey(manager, well, BRANCH, mode="branch", parent_id=first["id"], tie_in_md=300.0)
    got = sf.assess(manager, _entry(manager, f"calculation_cases:{case['id']}", well))
    assert got.state == sf.SOURCE_CHANGED
    assert "1 newer revision(s) exist, the newest is revision 3." in got.text
    assert "NOT recalculated" in got.text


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
    assert sf.summary(got) == {sf.NOT_LINKED: 1, sf.CURRENT: 0, sf.SOURCE_CHANGED: 0,
                               sf.SOURCE_REPLACED: 0, sf.SOURCE_FOREIGN: 0, sf.SOURCE_MISSING: 1}


def _link_case(manager, target_well, source_table, source_id, *, target=None, linked_at=None, source_well_id=None,
               source_wellbore_id=None, fingerprint=None):
    target = target or _case_using(manager, target_well, name=f"SYN linked to {source_table}:{source_id}")
    from core.calculation_cases import _source_row

    with manager.session_scope() as session:
        source = _source_row(session, source_table, source_id)
        if source is not None:
            source_well_id = getattr(source, "well_id", source_well_id)
            source_wellbore_id = getattr(source, "wellbore_id", source_wellbore_id)
            if fingerprint is None:
                fingerprint = record_identity.fingerprint(source_table, source)
            source_method = getattr(source, "method", None)
            source_version = getattr(source, "method_version", None)
        else:
            source_method = source_version = None
        session.add(CalculationSourceLink(
            case_id=target["id"], link_type="rerun_of", source_table=source_table, source_id=source_id,
            source_well_id=source_well_id, source_wellbore_id=source_wellbore_id,
            source_method=source_method, source_method_version=source_version,
            recalc_method="syn.method", recalc_method_version="v1", verification_status="SYNTHETIC",
            method_changed=False, source_fingerprint=fingerprint, created_at=linked_at or datetime.now(),
        ))
    return target


def _freshness_for_case(manager, well, case):
    return sf.assess(manager, _entry(manager, f"calculation_cases:{case['id']}", well))


def test_structured_lineage_with_a_content_fingerprint_is_current(env):
    manager, ids = env
    well = ids["A"][0]
    source = _case_using(manager, well, name="SYN lineage source")
    target = _link_case(manager, well, "calculation_cases", source["id"])
    got = _freshness_for_case(manager, well, target)
    assert got.state == sf.CURRENT
    assert got.sources[0].kind == sf.CALCULATION_LINK
    assert got.text == (f"Lineage source calculation_cases:{source['id']} matches the immutable content fingerprint "
                        "captured with the link.")


def test_structured_lineage_distinguishes_changed_missing_replaced_and_foreign_sources(env):
    manager, ids = env
    well_a, well_b = ids["A"][0], ids["B"][0]
    source = _case_using(manager, well_a, name="SYN lineage source")
    changed = _link_case(manager, well_a, "calculation_cases", source["id"],
                         linked_at=datetime(2999, 1, 1), fingerprint="D87fp1:" + "0" * 64)
    missing = _link_case(manager, well_a, "calculation_cases", 987654)
    replaced = _link_case(manager, well_a, "calculation_cases", source["id"],
                          linked_at=datetime(2000, 1, 1))
    foreign_source = _case_using(manager, well_b, name="SYN foreign lineage source")
    foreign = _link_case(manager, well_a, "calculation_cases", foreign_source["id"])

    assert _freshness_for_case(manager, well_a, changed).state == sf.SOURCE_CHANGED
    assert _freshness_for_case(manager, well_a, missing).state == sf.SOURCE_MISSING
    assert _freshness_for_case(manager, well_a, replaced).state == sf.SOURCE_REPLACED
    foreign_freshness = _freshness_for_case(manager, well_a, foreign)
    assert foreign_freshness.state == sf.SOURCE_FOREIGN
    assert "belongs to well" in foreign_freshness.text and "Foreign-well" in foreign_freshness.text


def test_lineage_without_supported_source_identity_is_honestly_not_linked(env):
    manager, ids = env
    well = ids["A"][0]
    with manager.session_scope() as session:
        report = DailyReport(well_id=well, report_date=datetime(2026, 1, 2).date(), report_number=1)
        session.add(report)
        session.flush()
        report_id = report.id
    target = _link_case(manager, well, "daily_reports", report_id)
    got = _freshness_for_case(manager, well, target)
    assert got.state == sf.NOT_LINKED
    assert "no supported content-identity contract" in got.text and "content freshness not assessed" in got.text

    well_b = ids["B"][0]
    with manager.session_scope() as session:
        foreign_report = DailyReport(well_id=well_b, report_date=datetime(2026, 1, 3).date(), report_number=2)
        session.add(foreign_report)
        session.flush()
        foreign_report_id = foreign_report.id
    foreign = _link_case(manager, well, "daily_reports", foreign_report_id)
    foreign_state = _freshness_for_case(manager, well, foreign)
    assert foreign_state.state == sf.SOURCE_FOREIGN
    assert "Foreign-well sources are not treated as current" in foreign_state.text

    unregistered = _case_using(manager, well, name="SYN unregistered lineage")
    with manager.session_scope() as session:
        session.add(CalculationSourceLink(
            case_id=unregistered["id"], link_type="rerun_of", source_table="synthetic_unregistered_table",
            source_id=123, source_well_id=well, source_wellbore_id=None, source_method=None,
            source_method_version=None, recalc_method="syn.method", recalc_method_version="v1",
            verification_status="SYNTHETIC", method_changed=False, source_fingerprint=None,
        ))
    unknown_state = _freshness_for_case(manager, well, unregistered)
    assert unknown_state.state == sf.NOT_LINKED
    assert "unregistered record type" in unknown_state.text and "cannot be assessed" in unknown_state.text

    supported_source = _case_using(manager, well, name="SYN supported source")
    mixed = _link_case(manager, well, "daily_reports", report_id)
    _link_case(manager, well, "calculation_cases", supported_source["id"], target=mixed)
    mixed_state = _freshness_for_case(manager, well, mixed)
    assert mixed_state.state == sf.NOT_LINKED
    assert {source.state for source in mixed_state.sources} == {sf.CURRENT, sf.NOT_LINKED}


def test_m318_root_survey_revision_reference_is_assessed(env):
    manager, ids = env
    well = ids["A"][0]
    first = _survey(manager, well)
    case = save_case(manager, calculator="SYN M318", name="SYN root survey reference",
                     inputs={"survey_revision_id": {"value": first["id"]},
                             "survey_stations_sha256": {"value": first["stations_sha256"]}},
                     results={"x": {"value": 1.0}}, method="m318.td_friction_sensitivity",
                     method_version="SYN v1", well_id=well)
    entry = _entry(manager, f"calculation_cases:{case['id']}", well)
    assert ch.survey_ref(entry.inputs) == first["id"]
    current = sf.assess(manager, entry)
    assert current.state == sf.CURRENT and current.sources[0].kind == sf.SURVEY
    _survey(manager, well, J2, mode="replace", parent_id=first["id"])
    changed = sf.assess(manager, entry)
    assert changed.state == sf.SOURCE_CHANGED and "newer revision(s) exist" in changed.text

    foreign_survey = _survey(manager, ids["B"][0])
    foreign_case = save_case(manager, calculator="SYN M318", name="SYN foreign root survey",
                             inputs={"survey_revision_id": {"value": foreign_survey["id"]}},
                             results={"x": {"value": 1.0}}, method="m318.td_friction_sensitivity",
                             method_version="SYN v1", well_id=well)
    foreign_entry = _entry(manager, f"calculation_cases:{foreign_case['id']}", well)
    foreign = sf.assess(manager, foreign_entry)
    assert foreign.state == sf.SOURCE_FOREIGN and "belongs to well" in foreign.text


def test_directional_plan_tie_in_survey_is_checked_after_plan_save(env):
    manager, ids = env
    well, bore = ids["A"]
    survey = _survey(manager, well)
    tie = sr.tie_in_from_revision(survey, md=300.0)
    plan = dp.save_plan(manager, well_id=well, wellbore_id=bore, name="SYN tied plan",
                        inputs=dp.plan_inputs([{"type": "hold", "length": 100.0}], tie_in=tie,
                                              azimuth_reference="true", depth_datum="RKB"))
    entry = _entry(manager, f"directional_plan_revisions:{plan['id']}", well)
    assert sf.source_refs(entry) == [(sf.SURVEY, survey["id"])]
    assert sf.assess(manager, entry).state == sf.CURRENT
    _survey(manager, well, J2, mode="replace", parent_id=survey["id"])
    stale = sf.assess(manager, entry)
    assert stale.state == sf.SOURCE_CHANGED and "survey revision 1" in stale.text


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
        assert "source changed: 1" in tab.status.text() and "nothing was recalculated" in tab.status.text()
        tab.select_rows([row])
        assert "Sources: Uses survey revision 1; 1 newer revision(s) exist" in tab.statuses_label.text()
    finally:
        tab.deleteLater()
