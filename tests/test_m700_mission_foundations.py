"""M700 integrated workbench service contracts; synthetic-only database and trajectories."""
from __future__ import annotations

import copy

import pytest

from core import calculation_cases as cc
from core import directional_plans as dp
from core import hydraulics_workflow as hw
from core import procedure_program as pp
from core import well_workspace as ww
from synthetic_operations import make_file_database


SYNTHETIC_VALUES = {
    "pumps": [{"name": "SYN P1", "output_bbl_stk": 0.1, "spm": 100.0, "max_pressure": 3000.0, "hp": 1000.0}],
    "pipes": [{"type": "Drill Pipe", "od": 5.0, "id": 4.276, "length": 2800.0, "weight": 19.5},
              {"type": "Drill Collar", "od": 6.5, "id": 2.8125, "length": 200.0, "weight": 90.0}],
    "casings": [{"type": "9 5/8 Casing", "od": 9.625, "id": 8.835, "from": 0.0, "to": 1000.0},
                {"type": "Open Hole", "od": 8.5, "id": 8.5, "from": 1000.0, "to": 3000.0}],
    "nozzles": [{"size": 12, "qty": 3}], "model": "Bingham Plastic", "confirmed": True,
    "mw": 90.0, "pv": 18.0, "yp": 12.0, "t600": 55.0, "t300": 35.0, "t6": 10.0, "t3": 8.0,
    "standpipe_length": 30.0, "standpipe_id": 4.0, "hose_length": 20.0, "hose_id": 3.0,
    "bit_diameter": 8.5, "well_type": "Vertical", "kop": 0.0, "eob": 0.0, "max_inc": 0.0,
    "build_rate": 0.0, "bit_depth": 3000.0,
}


def test_full_scenario_fingerprint_covers_sensitivities_and_observed_data_and_refuses_mutation():
    assert hw.snapshot_input_unit("snapshot.values.mw") == "pcf"
    assert hw.snapshot_input_unit("snapshot.values.pipes.0.length") == "m"
    assert hw.snapshot_input_unit("snapshot.options.flow_rates.0") == "gpm"
    assert hw.snapshot_input_unit("snapshot.options.nozzle_sets.0.0.0") == "32nds in"
    assert hw.snapshot_input_unit("snapshot.options.nozzle_sets.0.0.1") == "count"
    result = hw.evaluate(SYNTHETIC_VALUES, flow_rates=[450.0], nozzle_sets=[[(13, 3)]],
                         observed_spp_psi=2900.0, spp_tolerance_psi=100.0)
    assert result["status"] == "COMPUTED"
    inputs, _results = hw.case_payload(result)
    snap = inputs["snapshot"]["value"]
    assert inputs["snapshot_sha256"]["value"] == hw.snapshot_sha256(snap)
    assert inputs["values_sha256"]["value"] == hw.values_sha256(snap["values"])
    assert hw.replay_results(inputs, hw.METHOD_VERSION)

    for path, value in ((("options", "flow_rates"), [451.0]),
                        (("options", "observed_spp_psi"), 2910.0)):
        tampered = copy.deepcopy(inputs)
        target = tampered["snapshot"]["value"]
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value
        with pytest.raises(hw.IntegrityError, match="scenario.*SHA-256"):
            hw.replay_results(tampered, hw.METHOD_VERSION)


def test_legacy_v2_without_a_scenario_fingerprint_keeps_its_original_values_check():
    result = hw.evaluate(SYNTHETIC_VALUES)
    inputs, _results = hw.case_payload(result, hw.METHOD_VERSION_V2)
    inputs.pop("snapshot_sha256")
    assert hw.replay_results(inputs, hw.METHOD_VERSION_V2)
    inputs["snapshot"]["value"]["values"]["mw"] += 1.0
    with pytest.raises(hw.IntegrityError, match="input values.*SHA-256"):
        hw.replay_results(inputs, hw.METHOD_VERSION_V2)


def _synthetic_well(db, name="SYN-M700-WELL"):
    from core.database import Company, Project, Well

    code_suffix = "".join(char for char in name if char.isalnum())[-8:]
    with db.session_scope() as session:
        company = Company(name=f"SYNTHETIC M700 CO {code_suffix}", code=f"SYN700{code_suffix}")
        session.add(company)
        session.flush()
        project = Project(name=f"SYNTHETIC M700 FIELD {code_suffix}", code=f"SYN700F{code_suffix}",
                          company_id=company.id)
        session.add(project)
        session.flush()
        well = Well(name=name, code=name, project_id=project.id)
        session.add(well)
        session.flush()
        return well.id


def test_freshness_loads_only_pinned_revision_rows_and_aggregates_the_newer_count(tmp_path):
    from core import calculation_history as ch
    from core import source_freshness as sf
    from core import survey_revisions as sr

    db = make_file_database(tmp_path / "synthetic-freshness-bounded.db")
    try:
        well_id = _synthetic_well(db, "SYN-M700-FRESHNESS")
        stations = [{"md": 0.0, "inc": 0.0, "azi": 0.0}, {"md": 300.0, "inc": 0.0, "azi": 0.0}]
        first = sr.save_revision(db, well_id, stations, azimuth_reference="true", depth_datum="RKB")
        case = cc.save_case(db, calculator="SYN", name="SYN pinned survey", method="syn.method",
                            method_version="v1", well_id=well_id,
                            inputs={"extra:survey": {"label": "survey", "value": {
                                "revision_id": first["id"], "stations_sha256": first["stations_sha256"]}}},
                            results={"value": 1})
        previous = first
        for _ in range(24):
            previous = sr.save_revision(db, well_id, stations, mode="replace", parent_id=previous["id"],
                                        azimuth_reference="true", depth_datum="RKB")

        with db.session_scope() as session:
            loaded = sf._load(session, [(sf.SURVEY, first["id"])])
        assert set(loaded[sf.SURVEY]) == {first["id"]}   # never materialise every survey revision of the well
        assert loaded[sf.SURVEY][first["id"]]["newer_count"] == 24
        assert loaded[sf.SURVEY][first["id"]]["latest_newer_revision"] == 25

        entry = next(row for row in ch.load_history(db, well_id=well_id)
                     if row.key == f"calculation_cases:{case['id']}")
        assessed = sf.assess(db, entry)
        assert assessed.state == sf.SOURCE_CHANGED
        assert "24 newer revision(s) exist, the newest is revision 25." in assessed.text
        assert "NOT recalculated" in assessed.text
    finally:
        db.engine.dispose()


def test_saved_plan_requested_md_is_revision_pinned_and_read_only(tmp_path):
    db = make_file_database(tmp_path / "synthetic-plan-md.db")
    try:
        well_id = _synthetic_well(db, "SYN-M700-PLAN")
        inputs = dp.plan_inputs([{"type": "hold", "length": 100.0}], step=10.0,
                                azimuth_reference="true", depth_datum="RKB")
        plan = dp.save_plan(db, well_id=well_id, name="SYN vertical plan", inputs=inputs)
        before = dp.get_plan(db, plan["id"])
        point = dp.interpolate_plan_revision(db, plan["id"], 55.0, well_id=well_id)
        after = dp.get_plan(db, plan["id"])
        assert point["status"] == "INTERPOLATED" and point["md"] == pytest.approx(55.0)
        assert (point["plan_id"], point["plan_revision"], point["plan_result_sha256"]) == (
            plan["id"], plan["revision"], plan["results"]["result_sha256"])
        assert point["azi"] is None and point["azimuth_state"].startswith("UNDEFINED")
        assert before == after
        with pytest.raises(dp.PlanInterpolationError, match="belongs to well"):
            dp.interpolate_plan_revision(db, plan["id"], 55.0, well_id=well_id + 1)
        with pytest.raises(dp.PlanInterpolationError, match="outside the saved path"):
            dp.interpolate_plan_revision(db, plan["id"], 101.0, well_id=well_id)
    finally:
        db.engine.dispose()


def test_workspace_reports_bounded_freshness_and_leaves_all_cases_pageable(tmp_path, monkeypatch):
    from core import calculation_history as ch

    db = make_file_database(tmp_path / "synthetic-workspace-coverage.db")
    try:
        well_id = _synthetic_well(db, "SYN-M700-WORKSPACE")
        cases = [cc.save_case(db, calculator="SYN", name=f"SYN coverage case {index}",
                              inputs={"value": index}, results={"value": index}, method="syn.method",
                              method_version="v1", well_id=well_id) for index in range(3)]
        monkeypatch.setattr(ww, "FRESHNESS_SCAN_LIMIT", 1)
        area = ww._calculations(db, well_id)
        assert area.state == ww.ATTENTION
        assert "3 result(s)" in area.summary and "not linked: 1" in area.summary
        assert "checked 1 of 3; 2 older result(s) not checked here" in area.summary
        assert "paginated Calculation History" in area.summary
        count = ch.count_history(db, well_id=well_id)
        pages = [ch.load_history(db, well_id=well_id, limit=1, offset=offset) for offset in range(count)]
        assert {entry.record_id for page in pages for entry in page} == {case["id"] for case in cases}
    finally:
        db.engine.dispose()


def test_w14_guided_draft_links_only_current_case_and_never_generates_setpoints(tmp_path):
    db = make_file_database(tmp_path / "synthetic-w14-draft.db")
    try:
        well_id = _synthetic_well(db)
        result = hw.evaluate(SYNTHETIC_VALUES)
        case = hw.save_case(db, result, well_id=well_id)
        content = pp.content_from_engineering_cases(db, well_id, [case["id"]])
        assert content["schema"] == pp.SCHEMA_VERSION and content["template"] is None
        assert content["title"].startswith("SYN-M700-WELL — engineering-supported")
        assert len(content["steps"]) == 1 and len(content["steps"][0]["calc_refs"]) == 1
        reference = content["steps"][0]["calc_refs"][0]
        assert (reference["case_id"], reference["method"], reference["method_version"]) == (
            case["id"], hw.METHOD_ID, hw.METHOD_VERSION)
        all_text = " ".join([content["title"], content["objective"], content["steps"][0]["activity"],
                             content["steps"][0]["caution"], *content["hse"],
                             *(item["item"] for item in content["checklist"])])
        assert "no operating value was copied or inferred" in all_text.casefold()
        caution = content["steps"][0]["caution"].casefold()
        assert "review-only screening" in caution and "source freshness" in caution
        assert f"{result['base']['spp_psi']:.1f}" not in all_text
        ready = pp.readiness(db, well_id, content)
        assert any("review-only, not an operational sequence" in issue for issue in ready["blocking"])
        assert any("no site-specific HSE controls" in issue for issue in ready["blocking"])
        assert any("SCREENING" in warning for warning in ready["warnings"])
        assert any("NOT LINKED" in warning or "not assessed" in warning for warning in ready["warnings"])

        human_reviewed = copy.deepcopy(content)
        human_reviewed["steps"].append(pp.new_step("SYNTHETIC operator-reviewed procedure step"))
        human_reviewed["hse"] = ["SYNTHETIC well-specific barrier and emergency-response controls for review"]
        reviewed_readiness = pp.readiness(db, well_id, human_reviewed)
        assert reviewed_readiness["blocking"] == []

        from core.database import User
        with db.session_scope() as session:
            author = User(username="syn_m700_guided_author", password_hash="x", full_name="SYN Guided Author",
                          is_active=True)
            session.add(author)
            session.flush()
            author_id = author.id
        saved = pp.create_program(db, well_id, content, user_id=author_id, has_permission=lambda _permission: True)
        assert saved["status"] == pp.DRAFT and saved["content"]["steps"][0]["calc_refs"] == [reference]
        program_area = next(area for area in ww.overview(db, well_id) if area.key == "programs")
        assert program_area.state == ww.OK and "1 program(s) (Draft: 1)" in program_area.summary

        newer = hw.save_case(db, hw.evaluate(SYNTHETIC_VALUES, flow_rates=[450.0]), well_id=well_id)
        assert newer["id"] > case["id"]
        with pytest.raises(pp.ProgramError, match="case #.*STALE"):
            pp.content_from_engineering_cases(db, well_id, [case["id"]])
    finally:
        db.engine.dispose()


def test_guided_w14_draft_refuses_cross_well_saved_engineering_case(tmp_path):
    db = make_file_database(tmp_path / "synthetic-w14-scope.db")
    try:
        first_well, second_well = _synthetic_well(db, "SYN-M700-A"), _synthetic_well(db, "SYN-M700-B")
        case = hw.save_case(db, hw.evaluate(SYNTHETIC_VALUES), well_id=first_well)
        with pytest.raises(pp.ProgramError, match="belongs to well"):
            pp.content_from_engineering_cases(db, second_well, [case["id"]])
    finally:
        db.engine.dispose()


def test_saved_case_comparison_verifies_snapshots_discloses_differences_and_writes_nothing(tmp_path):
    db = make_file_database(tmp_path / "synthetic-m700.db")
    try:
        first = hw.evaluate(SYNTHETIC_VALUES, flow_rates=[450.0], observed_spp_psi=2900.0)
        second = hw.evaluate(SYNTHETIC_VALUES, flow_rates=[475.0], observed_spp_psi=2920.0)
        a = hw.save_case(db, first, well_id=None)
        b = hw.save_case(db, second, well_id=None)
        before_a, before_b = cc.get_case(db, a["id"]), cc.get_case(db, b["id"])

        outcome = hw.compare_saved_cases(db, a["id"], b["id"])
        after_a, after_b = cc.get_case(db, a["id"]), cc.get_case(db, b["id"])
        assert outcome["status"] == "COMPARABLE"
        assert [check["status"] for check in outcome["checks"]] == ["MATCH", "MATCH"]
        assert outcome["same_well"] and outcome["same_wellbore"] and outcome["same_version"]
        assert outcome["comparison"]["inputs"] and outcome["comparison"]["results"]
        assert before_a == after_a and before_b == after_b

        # A historical v2 snapshot is still replayable, but its stored scope/version differences must be disclosed.
        old_inputs, old_results = hw.case_payload(first, hw.METHOD_VERSION_V2)
        old_inputs.pop("snapshot_sha256")
        other_well_id = _synthetic_well(db, "SYN-M700-OTHER-WELL")
        legacy = cc.save_case(db, calculator=hw.CALCULATOR, name="SYN legacy M366 v2", inputs=old_inputs,
                              results=old_results, method=hw.METHOD_ID, method_version=hw.METHOD_VERSION_V2,
                              well_id=other_well_id)
        mixed = hw.compare_saved_cases(db, a["id"], legacy["id"])
        assert mixed["status"] == "COMPARABLE"
        assert [check["status"] for check in mixed["checks"]] == ["MATCH", "MATCH"]
        assert not mixed["same_well"] and not mixed["same_version"]
    finally:
        db.engine.dispose()
