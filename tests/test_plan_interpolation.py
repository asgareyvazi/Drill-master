"""R-4 requested-MD plan interpolation: exact minimum-curvature arc, saved-result integrity, and scope.

All path coordinates in this file are constructed independently from the closed-form circular-arc expression;
there is no operational or confidential data.
"""
from __future__ import annotations

import math

import pytest

from core import directional_plans as dp


def _quarter_arc():
    """A 100 m quarter-circle from vertical to horizontal, offset from the local origin."""
    length, beta = 100.0, math.pi / 2.0
    north0, east0, tvd0 = 12.0, -7.0, 500.0
    scale = length / (beta * math.sin(beta))
    # t1=(0,0,1), t2=(1,0,0), u=1 in the documented minimum-curvature integral.
    north1 = north0 + scale * (1.0 - math.cos(beta))
    east1 = east0
    tvd1 = tvd0 + scale * (math.cos(0.0) - math.cos(beta))
    return [
        {"md": 1000.0, "inc": 0.0, "azi": 45.0, "north": north0, "east": east0, "tvd": tvd0},
        {"md": 1100.0, "inc": 90.0, "azi": 0.0, "north": north1, "east": east1, "tvd": tvd1},
    ]


def _quarter_arc_midpoint():
    length, beta, u = 100.0, math.pi / 2.0, 0.5
    scale = length / (beta * math.sin(beta))
    return {
        "north": 12.0 + scale * (1.0 - math.cos(u * beta)),
        "east": -7.0,
        "tvd": 500.0 + scale * (math.cos((1.0 - u) * beta) - math.cos(beta)),
    }


def test_requested_md_uses_the_exact_minimum_curvature_arc_and_preserves_the_plan_origin():
    result = dp.interpolate_plan_stations(_quarter_arc(), 1050.0)
    golden = _quarter_arc_midpoint()
    assert result["status"] == "INTERPOLATED"
    assert result["md"] == pytest.approx(1050.0)
    assert result["north"] == pytest.approx(golden["north"], abs=1e-9)
    assert result["east"] == pytest.approx(golden["east"], abs=1e-9)
    assert result["tvd"] == pytest.approx(golden["tvd"], abs=1e-9)
    assert result["inc"] == pytest.approx(45.0, abs=1e-9)
    assert result["azi"] == pytest.approx(0.0, abs=1e-9)
    assert result["method"] == dp.PLAN_INTERPOLATION_METHOD
    assert result["units"] == {"length": "m", "angle": "deg"}


def test_vertical_endpoint_keeps_azimuth_explicitly_undefined_not_a_fabricated_direction():
    result = dp.interpolate_plan_stations(_quarter_arc(), 1000.0)
    assert result["inc"] == pytest.approx(0.0)
    assert result["azi"] is None
    assert result["azimuth_state"] == "UNDEFINED at vertical inclination"


@pytest.mark.parametrize("md", [999.0, 1101.0, float("nan"), float("inf")])
def test_invalid_or_out_of_range_requested_md_is_refused(md):
    with pytest.raises(dp.PlanInterpolationError):
        dp.interpolate_plan_stations(_quarter_arc(), md)


def test_non_monotone_and_non_reproducing_stored_geometry_are_refused():
    repeated = _quarter_arc()
    repeated[1]["md"] = repeated[0]["md"]
    with pytest.raises(dp.PlanInterpolationError, match="strictly increasing"):
        dp.interpolate_plan_stations(repeated, 1000.0)

    inconsistent = _quarter_arc()
    inconsistent[1]["north"] += 2.0
    with pytest.raises(dp.PlanInterpolationError, match="does not match"):
        dp.interpolate_plan_stations(inconsistent, 1050.0)


def _saved_plan():
    results = {"stations": _quarter_arc()}
    results["result_sha256"] = dp.result_fingerprint(results)
    return {"id": 71, "well_id": 4, "wellbore_id": 8, "plan_key": "SYN-PLAN-1", "name": "SYN plan",
            "revision": 3, "method": dp.METHOD, "method_version": dp.PLAN_VERSION,
            "inputs": dp.plan_inputs([], azimuth_reference="true", depth_datum="RKB"), "results": results}


def test_saved_revision_interpolation_checks_its_result_fingerprint_and_reports_revision_identity():
    plan = _saved_plan()
    output = dp.interpolate_plan_record(plan, 1050.0)
    assert (output["plan_id"], output["plan_key"], output["plan_revision"]) == (71, "SYN-PLAN-1", 3)
    assert output["well_id"] == 4 and output["wellbore_id"] == 8
    assert output["plan_method_version"] == dp.PLAN_VERSION
    assert output["azimuth_reference"] == "true" and output["depth_datum"] == "RKB"
    assert output["units"] == dp.PLAN_UNITS

    altered = {**plan, "results": {**plan["results"], "stations": [dict(row) for row in plan["results"]["stations"]]}}
    altered["results"]["stations"][1]["north"] += 0.2
    with pytest.raises(dp.PlanInterpolationError, match="SHA-256"):
        dp.interpolate_plan_record(altered, 1050.0)


def test_saved_revision_interpolation_refuses_missing_references_units_and_unknown_method():
    plan = _saved_plan()
    missing_references = {**plan, "inputs": dp.plan_inputs([])}
    with pytest.raises(dp.PlanInterpolationError, match="north reference and depth datum"):
        dp.interpolate_plan_record(missing_references, 1050.0)

    unsupported_units = {**plan, "inputs": {**plan["inputs"], "units": {"length": "ft", "angle": "deg"}}}
    with pytest.raises(dp.PlanInterpolationError, match="units.*not supported"):
        dp.interpolate_plan_record(unsupported_units, 1050.0)

    unknown_method = {**plan, "method_version": "unverified method v9"}
    with pytest.raises(dp.PlanInterpolationError, match="method/version is unsupported"):
        dp.interpolate_plan_record(unknown_method, 1050.0)


def test_interpolation_does_not_change_the_saved_result_payload():
    stations = _quarter_arc()
    before = [dict(row) for row in stations]
    dp.interpolate_plan_stations(stations, 1050.0)
    assert stations == before
