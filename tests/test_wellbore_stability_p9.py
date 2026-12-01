"""Phase 9: wellbore stability engine (``core.wellbore_stability``) against INDEPENDENT oracles.

1. The Kirsch field is checked against the equations of plane elasticity themselves (finite differences): both
   polar equilibrium equations, the compatibility condition ∇²(s_rr + s_tt) = 0, the wall boundary conditions and the
   far-field stress transformation. A transcription error in any coefficient fails these.
2. The limits are checked against hand arithmetic written out in each test (not computed by the engine).
3. Properties: the shear margin is monotone on the bisection interval, the root is a zero of the margin, and the
   closed form is recovered exactly when (and only when) hoop > axial > radial at the root.
"""
from __future__ import annotations

import json
import math
import random

import pytest

from core import wellbore_stability as ws

BASE = dict(tvd_m=3000.0, sv_mpa=69.0, shmax_mpa=60.0, shmin_mpa=48.0, pp_mpa=30.0, ucs_mpa=40.0,
            friction_angle_deg=30.0, tensile_mpa=5.0, poisson=0.25)
RHO_G_TVD = 1000.0 * 9.80665 * 3000.0 / 1e6        # MPa per SG at 3000 m = 29.41995


# ----------------------------------------------------------------------------------------- 1. elasticity oracle
def _field(r, theta, sh=60.0, sl=48.0, pw=35.0, radius=0.1):
    return ws.kirsch_stresses(sh, sl, pw, radius / r, theta)


@pytest.mark.parametrize("r", [0.11, 0.15, 0.3, 0.7])
@pytest.mark.parametrize("theta", [0.0, 0.4, 1.1, math.pi / 2, 2.5])
def test_kirsch_field_satisfies_polar_equilibrium(r, theta):
    h, k = 1e-5, 1e-5
    srr, stt, srt = _field(r, theta)
    dsrr_dr = (_field(r + h, theta)[0] - _field(r - h, theta)[0]) / (2 * h)
    dsrt_dt = (_field(r, theta + k)[2] - _field(r, theta - k)[2]) / (2 * k)
    dstt_dt = (_field(r, theta + k)[1] - _field(r, theta - k)[1]) / (2 * k)
    dsrt_dr = (_field(r + h, theta)[2] - _field(r - h, theta)[2]) / (2 * h)
    radial = dsrr_dr + dsrt_dt / r + (srr - stt) / r
    tangential = dstt_dt / r + dsrt_dr + 2 * srt / r
    assert abs(radial) < 1e-4 and abs(tangential) < 1e-4, (radial, tangential)


@pytest.mark.parametrize("r", [0.12, 0.2, 0.5])
@pytest.mark.parametrize("theta", [0.3, 1.0, 2.0])
def test_kirsch_field_satisfies_plane_compatibility(r, theta):
    def f(rr, tt):
        a, b, _c = _field(rr, tt)
        return a + b
    h, k = 1e-4, 1e-4
    f_rr = (f(r + h, theta) - 2 * f(r, theta) + f(r - h, theta)) / h ** 2
    f_r = (f(r + h, theta) - f(r - h, theta)) / (2 * h)
    f_tt = (f(r, theta + k) - 2 * f(r, theta) + f(r, theta - k)) / k ** 2
    laplacian = f_rr + f_r / r + f_tt / r ** 2
    assert abs(laplacian) < 1e-2 * (1 / r ** 2), laplacian     # finite-difference noise level


@pytest.mark.parametrize("theta", [0.0, 0.7, math.pi / 2, 2.2])
def test_kirsch_boundary_conditions_and_far_field(theta):
    srr, stt, srt = ws.kirsch_stresses(60.0, 48.0, 35.0, 1.0, theta)
    assert srr == pytest.approx(35.0) and srt == pytest.approx(0.0, abs=1e-12)
    assert stt == pytest.approx(60 + 48 - 2 * 12 * math.cos(2 * theta) - 35)
    far = ws.kirsch_stresses(60.0, 48.0, 35.0, 1e-6, theta)            # r = 10^6 R
    assert far[0] == pytest.approx(60 * math.cos(theta) ** 2 + 48 * math.sin(theta) ** 2, abs=1e-6)
    assert far[1] == pytest.approx(60 * math.sin(theta) ** 2 + 48 * math.cos(theta) ** 2, abs=1e-6)
    assert far[2] == pytest.approx(-(60 - 48) * math.sin(theta) * math.cos(theta), abs=1e-6)


def test_radius_ratio_outside_the_rock_is_refused():
    for bad in (0.0, 1.0001, -0.5):
        with pytest.raises(ValueError):
            ws.kirsch_stresses(60, 48, 30, bad, 0.0)


# ----------------------------------------------------------------------------------------- 2. hand arithmetic
def test_base_case_against_hand_calculation():
    # q = tan²(60°) = 3. θ = 90°: s_tt' = 3·60 - 48 - Pw - 30 = 102 - Pw; s_zz' = 69 + 2·0.25·12 - 30 = 45;
    # s_rr' = Pw - 30. Hoop > axial > radial, so 102 - Pw = 40 + 3(Pw - 30) -> 4 Pw = 152 -> Pw = 38 MPa.
    # Tensile: 3·48 - 60 - 30 + 5 = 59 MPa. Upper = min(59, Shmin 48) = 48. EMW: P / 29.41995.
    r = ws.evaluate(BASE)
    assert r.success and r.scope == "SCREENING" and r.method == ws.METHOD_ID
    v = r.values
    assert v["q"] == pytest.approx(3.0, rel=1e-12)
    assert v["collapse_mpa"] == pytest.approx(38.0, abs=1e-6)
    assert v["tensile_initiation_mpa"] == pytest.approx(59.0, abs=1e-12)
    assert v["window_lower_mpa"] == pytest.approx(38.0, abs=1e-6) and v["window_upper_mpa"] == 48.0
    assert v["collapse_sg"] == pytest.approx(38.0 / 29.41995, rel=1e-6)          # 1.29164
    assert v["window_upper_sg"] == pytest.approx(48.0 / 29.41995, rel=1e-6)      # 1.63155
    assert v["pore_pressure_sg"] == pytest.approx(30.0 / 29.41995, rel=1e-6)     # 1.01972
    assert v["window_open"] and v["lower_governed_by"] == "shear collapse"
    assert v["upper_governed_by"] == "Shmin (loss / propagation)"
    assert v["collapse_sigma1_component"] == "hoop" and v["collapse_sigma3_component"] == "radial"
    assert v["stress_regime"].startswith("normal faulting")
    assert r.warnings == []
    assert r.metadata["method_version"] == ws.METHOD_VERSION and r.metadata["inputs"]["ucs_mpa"] == 40.0


def test_axial_stress_as_sigma1_is_not_solved_with_the_closed_form():
    # Sv = 100: s_zz' = 100 + 6 - 30 = 76. For Pw > 26, s_tt' = 102 - Pw < 76, so s1' = 76 (axial), s3' = Pw - 30:
    # 76 = 40 + 3(Pw - 30) -> Pw = 42 MPa. The closed form (hoop as s1) would give 38 MPa (unsafe).
    r = ws.evaluate({**BASE, "sv_mpa": 100.0})
    assert r.values["collapse_mpa"] == pytest.approx(42.0, abs=1e-6)
    assert r.values["collapse_sigma1_component"] == "axial"
    assert any("axial stress" in w for w in r.warnings)


def test_no_window_case_against_hand_calculation():
    # UCS 0, φ 20°: q = (1 + sin20)/(1 - sin20) = 1.342020/0.657980 = 2.039607;
    # Pw = (3·60 - 48 - 0 + 30(q - 1)) / (1 + q) = (132 + 31.18821) / 3.039607 = 53.6873 MPa > Shmin 48.
    r = ws.evaluate({**BASE, "ucs_mpa": 0.0, "friction_angle_deg": 20.0})
    assert r.values["collapse_mpa"] == pytest.approx(53.6873, abs=1e-4)
    assert r.values["window_open"] is False
    assert any("NO MUD-WEIGHT WINDOW" in w for w in r.warnings) and r.validation_status == "warning"


def test_strong_rock_is_governed_by_pore_pressure():
    # UCS 200: at Pw = Pp the margin is 102 - 30 - 200 - 3·0 < 0, so the wall is stable at the pore pressure.
    r = ws.evaluate({**BASE, "ucs_mpa": 200.0})
    assert r.values["collapse_mpa"] is None and r.values["collapse_basis"] == "stable at Pp"
    assert r.values["window_lower_mpa"] == 30.0 and r.values["lower_governed_by"] == "pore pressure (kick)"


def test_tensile_initiation_governs_with_high_anisotropy():
    # SHmax 66: tensile = 3·48 - 66 - 30 + 5 = 53 > 48 still; SHmax 80: 3·48 - 80 - 30 + 5 = 39 < Shmin -> governs.
    r = ws.evaluate({**BASE, "shmax_mpa": 80.0, "sv_mpa": 90.0, "ucs_mpa": 120.0})
    assert r.values["tensile_initiation_mpa"] == pytest.approx(39.0)
    assert r.values["window_upper_mpa"] == pytest.approx(39.0)
    assert r.values["upper_governed_by"] == "tensile fracture initiation"


@pytest.mark.parametrize("mw_sg, expected", [
    (0.9, "below the pore pressure (kick risk)"),            # 26.48 MPa < 30
    (1.2, "below the shear-collapse pressure (breakout risk)"),   # 35.30 < 38
    (1.45, "inside the window"),                             # 42.66
    (1.70, "above Shmin (loss / fracture propagation risk)"),    # 50.01 > 48, < 59
    (2.10, "above the tensile fracture initiation pressure (fracture / loss risk)"),   # 61.78 > 59
])
def test_planned_mud_weight_is_classified(mw_sg, expected):
    r = ws.evaluate({**BASE, "mud_weight_sg": mw_sg})
    assert r.values["mud_weight_mpa"] == pytest.approx(mw_sg * 29.41995, rel=1e-6)
    assert r.values["mud_weight_check"] == expected
    assert (expected == "inside the window") == (not any("Planned mud weight" in w for w in r.warnings))


# ----------------------------------------------------------------------------------------- inputs
@pytest.mark.parametrize("field", [k for k, _l, _u in ws.INPUT_FIELDS])
def test_every_required_input_is_missing_never_defaulted(field):
    for blank in (None, ""):
        r = ws.evaluate({**BASE, field: blank})
        assert not r.success and r.validation_status == "missing_input" and field in r.error


def test_zero_tensile_strength_is_a_value_not_a_missing_input():
    r = ws.evaluate({**BASE, "tensile_mpa": 0.0})
    assert r.success and r.values["tensile_initiation_mpa"] == pytest.approx(54.0)    # 144 - 60 - 30 + 0


@pytest.mark.parametrize("change, words", [
    ({"tvd_m": 0.0}, "TVD"), ({"shmax_mpa": 40.0}, "SHmax"), ({"pp_mpa": 48.0}, "pore pressure must be below"),
    ({"friction_angle_deg": 90.0}, "friction"), ({"poisson": 0.5}, "Poisson"), ({"ucs_mpa": -1.0}, "UCS"),
    ({"mud_weight_sg": 0.0}, "mud weight"), ({"sv_mpa": "abc"}, "Invalid numeric"), ({"pp_mpa": -1.0}, "negative"),
])
def test_invalid_inputs_are_refused_with_the_reason(change, words):
    r = ws.evaluate({**BASE, **change})
    assert not r.success and r.validation_status == "error" and words in r.error


# ----------------------------------------------------------------------------------------- 3. properties
def _random_inputs(rng):
    shmin = rng.uniform(20, 80)
    return ws.Inputs(tvd_m=rng.uniform(500, 6000), sv_mpa=rng.uniform(20, 150), shmax_mpa=shmin + rng.uniform(0, 40),
                     shmin_mpa=shmin, pp_mpa=rng.uniform(0, shmin * 0.95), ucs_mpa=rng.uniform(0, 150),
                     friction_angle_deg=rng.uniform(10, 50), tensile_mpa=rng.uniform(0, 10),
                     poisson=rng.uniform(0, 0.45))


def test_shear_margin_is_monotone_on_the_bisection_interval():
    rng = random.Random(9)
    for _ in range(300):
        inp = _random_inputs(rng)
        lo, hi = inp.pp_mpa, (3 * inp.shmax_mpa - inp.shmin_mpa) / 2
        grid = [lo + (hi - lo) * i / 50 for i in range(51)]
        margins = [ws.shear_margin(inp, p) for p in grid]
        assert all(b <= a + 1e-9 for a, b in zip(margins, margins[1:]))


def test_collapse_root_is_a_zero_and_matches_the_closed_form_only_for_standard_ordering():
    rng = random.Random(17)
    standard = other = 0
    for _ in range(400):
        inp = _random_inputs(rng)
        root, how = ws.collapse_pressure(inp)
        if how != "bisection":
            continue
        assert abs(ws.shear_margin(inp, root)) < 1e-6
        s_tt = 3 * inp.shmax_mpa - inp.shmin_mpa - root
        s_zz = inp.sv_mpa + 2 * inp.poisson * (inp.shmax_mpa - inp.shmin_mpa)
        q = ws.mc_q(inp.friction_angle_deg)
        closed = (3 * inp.shmax_mpa - inp.shmin_mpa - inp.ucs_mpa + inp.pp_mpa * (q - 1)) / (1 + q)
        if s_tt >= s_zz >= root:
            standard += 1
            assert root == pytest.approx(closed, abs=1e-6)
        elif s_zz > s_tt:
            other += 1
            assert root > closed - 1e-9          # the closed form would understate the required mud weight
    assert standard > 20 and other > 5


# ----------------------------------------------------------------------------------------- persistence / history
def test_verify_case_matches_detects_changes_and_refuses_unknown_versions():
    r = ws.evaluate({**BASE, "mud_weight_sg": 1.45})
    inputs, results = ws.case_payload(r)
    assert ws.verify_case(inputs, results, ws.METHOD_VERSION)["status"] == "MATCH"
    tampered = {**results, "collapse_mpa": {"value": 30.0}}
    outcome = ws.verify_case(inputs, tampered, ws.METHOD_VERSION)
    assert outcome["status"] == "DIFFERENT" and outcome["differences"][0]["field_id"] == "collapse_mpa"
    assert ws.verify_case(inputs, results, "some future v9")["status"] == "NOT_REPRODUCIBLE"
    assert ws.verify_case({**inputs, "ucs_mpa": None}, results, ws.METHOD_VERSION)["status"] == "UNREADABLE"


def test_failed_evaluation_cannot_be_saved():
    with pytest.raises(ValueError):
        ws.case_payload(ws.evaluate({**BASE, "ucs_mpa": None}))


def test_hoop_profile_peaks_at_the_shmin_azimuth():
    profile = ws.hoop_profile(BASE, 38.0, steps=36)
    peak = max(profile, key=lambda row: row[1])
    low = min(profile, key=lambda row: row[1])
    assert peak[0] == pytest.approx(90.0) and peak[1] == pytest.approx(102 - 38)
    assert low[0] in (0.0, 180.0) and low[1] == pytest.approx(144 - 60 - 38 - 30)


# ----------------------------------------------------------------------------------------- depth profile
def _profile_rows():
    return [dict(BASE),                                                       # 3000 m: collapse 38, upper 48
            {**BASE, "tvd_m": 3500.0},                                        # same stresses, deeper
            {**BASE, "tvd_m": 3800.0, "ucs_mpa": ""},                         # MISSING UCS
            {**BASE, "tvd_m": 4000.0, "ucs_mpa": 0.0, "friction_angle_deg": 20.0}]   # no window (53.6873 > 48)


def test_profile_against_hand_calculation_per_depth():
    r = ws.evaluate_profile(_profile_rows())
    assert r.success and r.scope == "SCREENING" and r.validation_status == "warning"
    v = r.values
    assert v["rows"] == 4 and v["evaluated"] == 3
    assert [p["tvd_m"] for p in v["points"]] == [3000.0, 3500.0, 4000.0]          # row 3 not plotted
    per_sg_3500 = 1000.0 * 9.80665 * 3500.0 / 1e6                                 # 34.323275 MPa per SG
    p1, p2, p4 = v["points"]
    assert p1["collapse_sg"] == pytest.approx(38.0 / RHO_G_TVD, rel=1e-6)
    assert p2["collapse_sg"] == pytest.approx(38.0 / per_sg_3500, rel=1e-6)          # 1.10712
    assert p2["window_upper_sg"] == pytest.approx(48.0 / per_sg_3500, rel=1e-6)
    assert p4["window_open"] is False and p4["collapse_sg"] == pytest.approx(
        53.6873 / (1000.0 * 9.80665 * 4000.0 / 1e6), rel=1e-5)
    assert v["row_status"][2] == {"row": 3, "status": "MISSING", "message": "ucs_mpa"}
    assert v["no_window_tvd"] == [4000.0]
    # narrowest open window: (48 - 38) / 34.323275 at 3500 m < (48 - 38) / 29.41995 at 3000 m
    assert v["narrowest"]["tvd_m"] == 3500.0
    assert v["narrowest"]["width_sg"] == pytest.approx(10.0 / per_sg_3500, rel=1e-6)
    assert any("Row 3: MISSING ucs_mpa - not evaluated, not plotted." == w for w in r.warnings)
    assert any("NO MUD-WEIGHT WINDOW at TVD 4000 m." == w for w in r.warnings)


def test_profile_refuses_unordered_depths_and_empty_input_and_keeps_a_zero_pore_pressure_depth():
    bad = ws.evaluate_profile([{**BASE, "tvd_m": 3000.0}, {**BASE, "tvd_m": 2500.0}])
    assert not bad.success and "TVD must increase strictly" in bad.error
    assert ws.evaluate_profile([]).validation_status == "missing_input"
    none_ok = ws.evaluate_profile([{**BASE, "ucs_mpa": ""}])
    assert not none_ok.success and "no row could be evaluated" in none_ok.error
    # regression (found in review): a valid row with Pp = 0 must keep its TVD
    zero = ws.evaluate_profile([{**BASE, "tvd_m": 500.0, "pp_mpa": 0.0}])
    assert zero.success and zero.values["points"][0]["tvd_m"] == 500.0


def test_profile_planned_mud_weight_outside_is_listed_per_depth():
    rows = [{**BASE, "mud_weight_sg": 1.45}, {**BASE, "tvd_m": 3500.0, "mud_weight_sg": 1.45}]
    # 1.45 SG at 3500 m = 49.77 MPa > Shmin 48 (< tensile 59) -> above Shmin
    r = ws.evaluate_profile(rows)
    assert r.values["mud_weight_outside"] == [{"tvd_m": 3500.0, "check": "above Shmin (loss / fracture propagation "
                                                                           "risk)"}]


def test_profile_case_recheck_matches_and_detects_tampering():
    r = ws.evaluate_profile(_profile_rows())
    inputs, results = ws.profile_case_payload(r)
    stored = json.loads(json.dumps(results))
    assert ws.verify_case(inputs, stored, ws.METHOD_VERSION)["status"] == "MATCH"
    stored["points"]["value"][1]["collapse_sg"] += 0.01
    out = ws.verify_case(inputs, stored, ws.METHOD_VERSION)
    assert out["status"] == "DIFFERENT" and out["differences"][0]["field_id"] == "TVD 3500.0: collapse_sg"
    assert ws.verify_case(inputs, stored, "v0")["status"] == "NOT_REPRODUCIBLE"
