"""Wellbore stability: linear-elastic Kirsch wall stresses, Mohr-Coulomb shear and the mud-weight window (Phase 9).

SCREENING method for a VERTICAL well whose axis is a principal stress direction (Sv vertical, SHmax and Shmin
horizontal). Inputs are TOTAL stresses and pore pressure in MPa at one true vertical depth.

Equations (compression positive; theta measured from the SHmax azimuth)
---------------------------------------------------------------------
Kirsch (1898) plane solution for a circular hole of radius R in an infinite linear-elastic, isotropic plate under
far-field SHmax, Shmin with internal pressure Pw, at radius r >= R::

    s_rr = (SH+Sh)/2 (1 - R²/r²) + (SH-Sh)/2 (1 - 4R²/r² + 3R⁴/r⁴) cos2θ + Pw R²/r²
    s_tt = (SH+Sh)/2 (1 + R²/r²) - (SH-Sh)/2 (1 + 3R⁴/r⁴) cos2θ - Pw R²/r²
    s_rt = -(SH-Sh)/2 (1 + 2R²/r² - 3R⁴/r⁴) sin2θ

At the wall (r = R), with plane strain for the axial stress::

    s_rr = Pw,   s_tt = SH + Sh - 2(SH - Sh) cos2θ - Pw,   s_zz = Sv - 2ν(SH - Sh) cos2θ,   s_rt = 0

The field is verified in ``tests/test_wellbore_stability_p9.py`` against the equations of elasticity themselves
(both polar equilibrium equations, the plane compatibility condition ∇²(s_rr + s_tt) = 0, the wall boundary
conditions and the far-field limit), so the implementation does not rest on a transcription of a textbook alone.
Textbook form of the same equations: Kirsch (1898); Jaeger, Cook & Zimmerman, *Fundamentals of Rock Mechanics*
(2007) §8; Zoback, *Reservoir Geomechanics* (2007) §6; Fjær et al., *Petroleum Related Rock Mechanics* (2008) §4.

Effective stress: s' = s - Pp (Terzaghi, Biot coefficient 1). Mohr-Coulomb in principal effective stresses with the
intermediate stress ignored::

    s1' = UCS + q s3',   q = (1 + sin φ) / (1 - sin φ) = tan²(45° + φ/2)

Limits
------
* Shear collapse (breakout initiation), lower bound: the critical wall position is θ = 90° (Shmin azimuth), where
  s_tt and s_zz are largest. The three effective wall stresses are SORTED (s1 = largest, s3 = smallest) for every
  pressure, so the common closed form (3SH - Sh - UCS + Pp(q - 1))/(1 + q), which assumes s_tt > s_zz > s_rr,
  is NOT used when s_zz is the largest stress. For Pp <= Pw <= (3SH - Sh)/2 the margin s1' - UCS - q s3' is
  non-increasing in Pw (s_tt falls, s_rr rises, s_zz is constant), so the collapse pressure is found by bisection.
  Collapse below the pore pressure (underbalanced shear) is NOT ASSESSED: the window's lower bound is then Pp.
* Tensile fracture initiation (axial), upper bound: at θ = 0° (SHmax azimuth) s_tt' = 3Sh - SH - Pw - Pp reaches
  -T0, so Pw_frac = 3Sh - SH - Pp + T0 (impermeable wall, no thermal stress).
* Loss / fracture propagation, upper bound: Shmin (conservative: the window upper bound is the lower of the two).
* NOT ASSESSED: deviated wells, stress-to-wellbore rotation, poroelastic and thermal terms, permeable wall, strength
  anisotropy / weak bedding, time-dependent and chemical effects, breakout-width allowance (zero breakout is the
  criterion), high-pressure shear at s_rr > s_tt, the intermediate principal stress (Mogi-Coulomb, Lade).

EMW (specific gravity) = P / (ρ_w g TVD) with ρ_w = 1000 kg/m³ and g = 9.80665 m/s² (exact definitions; the UI
converts SG to ppg through ``core.unit_manager``).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Tuple

from core.engineering.result import EngineeringError, EngineeringResult, MissingInputError, ok, require_number

METHOD_ID = "p9.wellbore_stability.kirsch_mc_vertical"
METHOD_VERSION = "P9 Kirsch + Mohr-Coulomb vertical-well mud-weight window v1"
SUPPORTED_VERSIONS = (METHOD_VERSION,)
CALCULATOR = "Planning › Wellbore Stability"
SCOPE = "SCREENING"
LABEL = ("SCREENING — linear-elastic Kirsch + Mohr-Coulomb, vertical well, impermeable wall, no thermal or "
         "poroelastic terms; not a substitute for a reviewed geomechanical model")
G = 9.80665                    # m/s², standard gravity (exact)
WATER_KG_M3 = 1000.0           # SG reference density
BISECTION_TOL_MPA = 1e-9
VALUE_TOLERANCE = 1e-6         # re-check tolerance (MPa / SG) for stored results

INPUT_FIELDS: Tuple[Tuple[str, str, str], ...] = (
    ("tvd_m", "True vertical depth", "m"),
    ("sv_mpa", "Vertical stress Sv", "MPa"),
    ("shmax_mpa", "Max horizontal stress SHmax", "MPa"),
    ("shmin_mpa", "Min horizontal stress Shmin", "MPa"),
    ("pp_mpa", "Pore pressure Pp", "MPa"),
    ("ucs_mpa", "Unconfined compressive strength UCS", "MPa"),
    ("friction_angle_deg", "Internal friction angle φ", "deg"),
    ("tensile_mpa", "Tensile strength T0", "MPa"),
    ("poisson", "Poisson's ratio ν", "-"),
)
OPTIONAL_FIELDS: Tuple[Tuple[str, str, str], ...] = (("mud_weight_sg", "Planned mud weight (EMW)", "SG"),)

ASSUMPTIONS = [
    "Vertical well; Sv, SHmax and Shmin are principal stresses (no rotation).",
    "Linear-elastic, isotropic, homogeneous rock; plane strain along the well axis.",
    "Impermeable wall (mud cake); effective stress with Biot coefficient 1; no thermal or poroelastic terms.",
    "Mohr-Coulomb shear with the intermediate principal stress ignored; zero breakout allowed.",
    "Upper bound = min(tensile fracture initiation, Shmin); high-pressure shear is not assessed.",
    "EMW = P / (1000 kg/m³ × 9.80665 m/s² × TVD).",
]


@dataclass(frozen=True)
class Inputs:
    tvd_m: float
    sv_mpa: float
    shmax_mpa: float
    shmin_mpa: float
    pp_mpa: float
    ucs_mpa: float
    friction_angle_deg: float
    tensile_mpa: float
    poisson: float
    mud_weight_sg: Optional[float] = None


class StabilityInputError(EngineeringError):
    """An input that is present but physically or methodologically invalid."""


# ------------------------------------------------------------------------------------------- elementary equations
def kirsch_stresses(shmax: float, shmin: float, pw: float, radius_ratio: float, theta_rad: float
                    ) -> Tuple[float, float, float]:
    """Total (s_rr, s_tt, s_rt) at r = R / ``radius_ratio`` (0 < ratio <= 1; 1 = wall) and angle θ from SHmax."""
    if not 0.0 < radius_ratio <= 1.0:
        raise ValueError("radius_ratio = R/r must be in (0, 1]")
    a2 = radius_ratio ** 2
    a4 = a2 * a2
    mean, dev = (shmax + shmin) / 2.0, (shmax - shmin) / 2.0
    c2, s2 = math.cos(2.0 * theta_rad), math.sin(2.0 * theta_rad)
    srr = mean * (1.0 - a2) + dev * (1.0 - 4.0 * a2 + 3.0 * a4) * c2 + pw * a2
    stt = mean * (1.0 + a2) - dev * (1.0 + 3.0 * a4) * c2 - pw * a2
    srt = -dev * (1.0 + 2.0 * a2 - 3.0 * a4) * s2
    return srr, stt, srt


def wall_stresses(inp: Inputs, pw: float, theta_rad: float) -> Dict[str, float]:
    """Total wall stresses (MPa) at angle θ from SHmax for wellbore pressure ``pw``."""
    c2 = math.cos(2.0 * theta_rad)
    return {"srr": pw,
            "stt": inp.shmax_mpa + inp.shmin_mpa - 2.0 * (inp.shmax_mpa - inp.shmin_mpa) * c2 - pw,
            "szz": inp.sv_mpa - 2.0 * inp.poisson * (inp.shmax_mpa - inp.shmin_mpa) * c2}


def mc_q(friction_angle_deg: float) -> float:
    """Mohr-Coulomb passive coefficient q = (1 + sin φ)/(1 - sin φ)."""
    s = math.sin(math.radians(friction_angle_deg))
    return (1.0 + s) / (1.0 - s)


def principal_effective(inp: Inputs, pw: float, theta_rad: float) -> Tuple[float, float, float]:
    """(s1', s2', s3') at the wall, sorted largest first (s_rt = 0 at the wall, so these are principal)."""
    w = wall_stresses(inp, pw, theta_rad)
    eff = sorted((w["srr"] - inp.pp_mpa, w["stt"] - inp.pp_mpa, w["szz"] - inp.pp_mpa), reverse=True)
    return eff[0], eff[1], eff[2]


def shear_margin(inp: Inputs, pw: float, theta_rad: float = math.pi / 2.0) -> float:
    """s1' - (UCS + q s3'); > 0 means Mohr-Coulomb shear failure at that wall position."""
    s1, _s2, s3 = principal_effective(inp, pw, theta_rad)
    return s1 - (inp.ucs_mpa + mc_q(inp.friction_angle_deg) * s3)


def emw_sg(pressure_mpa: float, tvd_m: float) -> float:
    return pressure_mpa * 1e6 / (WATER_KG_M3 * G * tvd_m)


def pressure_from_sg(sg: float, tvd_m: float) -> float:
    return sg * WATER_KG_M3 * G * tvd_m / 1e6


def stress_regime(inp: Inputs) -> str:
    sv, sh_max, sh_min = inp.sv_mpa, inp.shmax_mpa, inp.shmin_mpa
    if sv >= sh_max >= sh_min:
        return "normal faulting (Sv ≥ SHmax ≥ Shmin)"
    if sh_max >= sv >= sh_min:
        return "strike-slip (SHmax ≥ Sv ≥ Shmin)"
    return "reverse faulting (SHmax ≥ Shmin ≥ Sv)"


# ------------------------------------------------------------------------------------------- limits
def collapse_pressure(inp: Inputs) -> Tuple[Optional[float], str]:
    """Lowest Pw >= Pp with no shear failure at θ = 90°, and how it was decided.

    Returns (None, "stable at Pp") when the wall is shear-stable at Pw = Pp, and (None, "no stable pressure") when
    it fails at every Pw up to s_tt = s_rr (the end of the interval on which the margin is monotone).
    """
    theta = math.pi / 2.0
    lo = inp.pp_mpa
    hi = (3.0 * inp.shmax_mpa - inp.shmin_mpa) / 2.0          # s_tt = s_rr at θ = 90°
    if shear_margin(inp, lo, theta) <= 0.0:
        return None, "stable at Pp"
    if hi <= lo or shear_margin(inp, hi, theta) > 0.0:
        return None, "no stable pressure"
    while hi - lo > BISECTION_TOL_MPA:
        mid = 0.5 * (lo + hi)
        if shear_margin(inp, mid, theta) > 0.0:
            lo = mid
        else:
            hi = mid
    return hi, "bisection"


def tensile_initiation_pressure(inp: Inputs) -> float:
    """Pw at which the effective hoop stress at θ = 0° reaches -T0 (axial fracture initiation)."""
    return 3.0 * inp.shmin_mpa - inp.shmax_mpa - inp.pp_mpa + inp.tensile_mpa


# ------------------------------------------------------------------------------------------- validation
def parse_inputs(raw: Mapping[str, Any]) -> Inputs:
    """Required numbers (never defaulted) and their physical ranges; raises MissingInputError / StabilityInputError."""
    values = {key: require_number(raw.get(key), key) for key, _label, _unit in INPUT_FIELDS}
    mw = raw.get("mud_weight_sg")
    values["mud_weight_sg"] = None if mw is None or mw == "" else require_number(mw, "mud_weight_sg")
    inp = Inputs(**values)
    if inp.tvd_m <= 0:
        raise StabilityInputError("TVD must be greater than zero")
    for key in ("sv_mpa", "shmax_mpa", "shmin_mpa"):
        if getattr(inp, key) <= 0:
            raise StabilityInputError(f"{key} must be greater than zero")
    if inp.pp_mpa < 0:
        raise StabilityInputError("pore pressure cannot be negative")
    if inp.shmax_mpa < inp.shmin_mpa:
        raise StabilityInputError("SHmax must be greater than or equal to Shmin (check the order of the inputs)")
    if inp.pp_mpa >= inp.shmin_mpa:
        raise StabilityInputError("pore pressure must be below Shmin (otherwise the formation is already at "
                                  "fracture pressure and no window exists)")
    if inp.ucs_mpa < 0 or inp.tensile_mpa < 0:
        raise StabilityInputError("UCS and tensile strength cannot be negative")
    if not 0.0 < inp.friction_angle_deg < 90.0:
        raise StabilityInputError("the friction angle must be between 0 and 90 degrees")
    if not 0.0 <= inp.poisson < 0.5:
        raise StabilityInputError("Poisson's ratio must be in [0, 0.5)")
    if inp.mud_weight_sg is not None and inp.mud_weight_sg <= 0:
        raise StabilityInputError("the planned mud weight must be greater than zero")
    return inp


# ------------------------------------------------------------------------------------------- evaluation
def evaluate(raw: Mapping[str, Any]) -> EngineeringResult:
    """The structured result: limits (MPa and SG), window status, governing limits, warnings and provenance."""
    from core.engineering.result import EngineeringResult as _Result

    try:
        inp = parse_inputs(raw)
    except MissingInputError as exc:
        return _Result(success=False, error=f"MISSING_INPUT: {exc.field}", validation_status="missing_input",
                       scope="PARTIAL", method=METHOD_ID, metadata=_meta(raw))
    except EngineeringError as exc:
        return _Result(success=False, error=f"INVALID_INPUT: {exc}", validation_status="error", scope=SCOPE,
                       method=METHOD_ID, metadata=_meta(raw))

    warnings: List[str] = []
    collapse, how = collapse_pressure(inp)
    p_frac = tensile_initiation_pressure(inp)
    lower = inp.pp_mpa if collapse is None else max(inp.pp_mpa, collapse)
    lower_governed = "pore pressure (kick)" if collapse is None or collapse <= inp.pp_mpa else "shear collapse"
    if how == "no stable pressure":
        lower = math.inf
        lower_governed = "shear collapse (no stable pressure)"
        warnings.append("Shear failure at every wellbore pressure up to the point where hoop and radial stress are "
                        "equal: no shear-stable mud weight exists under these assumptions.")
    upper = min(p_frac, inp.shmin_mpa)
    upper_governed = "tensile fracture initiation" if p_frac <= inp.shmin_mpa else "Shmin (loss / propagation)"
    if p_frac <= inp.pp_mpa:
        warnings.append("Tensile fracture initiation is at or below the pore pressure (high stress anisotropy): "
                        "drilling-induced tensile fractures are expected at any overbalance.")
    szz0 = wall_stresses(inp, inp.pp_mpa, 0.0)["szz"] - inp.pp_mpa
    if szz0 < -inp.tensile_mpa:
        warnings.append("The effective axial stress at the wall is tensile beyond T0 independently of mud weight "
                        "(transverse fractures): outside this model.")
    window_open = math.isfinite(lower) and lower < upper
    if not window_open:
        warnings.append("NO MUD-WEIGHT WINDOW: the lower bound is not below the upper bound.")

    values: Dict[str, Any] = {
        "pore_pressure_mpa": inp.pp_mpa, "pore_pressure_sg": emw_sg(inp.pp_mpa, inp.tvd_m),
        "collapse_mpa": collapse, "collapse_sg": None if collapse is None else emw_sg(collapse, inp.tvd_m),
        "collapse_basis": how,
        "tensile_initiation_mpa": p_frac, "tensile_initiation_sg": emw_sg(p_frac, inp.tvd_m),
        "shmin_mpa": inp.shmin_mpa, "shmin_sg": emw_sg(inp.shmin_mpa, inp.tvd_m),
        "window_lower_mpa": lower if math.isfinite(lower) else None,
        "window_lower_sg": emw_sg(lower, inp.tvd_m) if math.isfinite(lower) else None,
        "window_upper_mpa": upper, "window_upper_sg": emw_sg(upper, inp.tvd_m),
        "window_open": window_open, "lower_governed_by": lower_governed, "upper_governed_by": upper_governed,
        "stress_regime": stress_regime(inp), "q": mc_q(inp.friction_angle_deg),
    }
    if collapse is not None:
        s1, s2, s3 = principal_effective(inp, collapse, math.pi / 2.0)
        w = wall_stresses(inp, collapse, math.pi / 2.0)
        values["collapse_sigma1_component"] = _component(w, inp.pp_mpa, s1)
        values["collapse_sigma3_component"] = _component(w, inp.pp_mpa, s3)
        if values["collapse_sigma1_component"] != "hoop":
            warnings.append("At collapse the axial stress, not the hoop stress, is the largest principal stress: "
                            "the common closed-form breakout pressure would be wrong here; the sorted-stress "
                            "solution is used.")
    if inp.mud_weight_sg is not None:
        values["mud_weight_sg"] = inp.mud_weight_sg
        values["mud_weight_mpa"] = pressure_from_sg(inp.mud_weight_sg, inp.tvd_m)
        values["mud_weight_check"] = check_mud_weight(values, values["mud_weight_mpa"], inp.pp_mpa)
        if values["mud_weight_check"] != "inside the window":
            warnings.append(f"Planned mud weight {inp.mud_weight_sg:g} SG: {values['mud_weight_check']}.")
    return ok(values=values, unit="MPa / SG", method=METHOD_ID, assumptions=list(ASSUMPTIONS), warnings=warnings,
              metadata=_meta(raw), scope=SCOPE,
              formula="Kirsch wall stresses; Mohr-Coulomb s1' = UCS + q s3' (sorted); Pw_frac = 3Sh - SH - Pp + T0")


def check_mud_weight(values: Mapping[str, Any], mw_mpa: float, pp_mpa: float) -> str:
    """Classify a planned mud pressure against the computed limits (most severe first)."""
    if mw_mpa < pp_mpa:
        return "below the pore pressure (kick risk)"
    lower = values.get("window_lower_mpa")
    if lower is None or (values.get("collapse_mpa") is not None and mw_mpa < values["collapse_mpa"]):
        return "below the shear-collapse pressure (breakout risk)"
    if mw_mpa > values["tensile_initiation_mpa"]:
        return "above the tensile fracture initiation pressure (fracture / loss risk)"
    if mw_mpa > values["shmin_mpa"]:
        return "above Shmin (loss / fracture propagation risk)"
    return "inside the window"


def _component(wall: Mapping[str, float], pp: float, value: float) -> str:
    """Which wall stress (radial / hoop / axial) a sorted principal value came from."""
    names = {"srr": "radial", "stt": "hoop", "szz": "axial"}
    return names[min(names, key=lambda k: abs((wall[k] - pp) - value))]


def _meta(raw: Mapping[str, Any]) -> Dict[str, Any]:
    keys = [k for k, _l, _u in INPUT_FIELDS + OPTIONAL_FIELDS]
    return {"method_id": METHOD_ID, "method_version": METHOD_VERSION, "label": LABEL,
            "inputs": {k: raw.get(k) for k in keys},
            "units": {k: u for k, _l, u in INPUT_FIELDS + OPTIONAL_FIELDS}}


def hoop_profile(raw: Mapping[str, Any], pw_mpa: float, steps: int = 72) -> List[Tuple[float, float, float]]:
    """(θ deg, effective hoop, effective axial) around the wall for a chart; θ from SHmax, 0..180°."""
    inp = parse_inputs(raw)
    out = []
    for i in range(steps + 1):
        theta = math.pi * i / steps
        w = wall_stresses(inp, pw_mpa, theta)
        out.append((math.degrees(theta), w["stt"] - inp.pp_mpa, w["szz"] - inp.pp_mpa))
    return out


# ------------------------------------------------------------------------------------------- persistence
RESULT_KEYS = ("pore_pressure_mpa", "collapse_mpa", "tensile_initiation_mpa", "shmin_mpa", "window_lower_mpa",
               "window_upper_mpa", "pore_pressure_sg", "collapse_sg", "tensile_initiation_sg", "shmin_sg",
               "window_lower_sg", "window_upper_sg", "mud_weight_sg", "mud_weight_mpa")


def case_payload(result: EngineeringResult) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """(inputs, results) for ``calculation_cases.save_case``: the frozen inputs and the full-precision results."""
    if not result.success:
        raise ValueError("only a successful evaluation can be saved")
    inputs = {k: v for k, v in result.metadata["inputs"].items() if v is not None and v != ""}
    results: Dict[str, Any] = {k: {"value": result.values.get(k)} for k in RESULT_KEYS if k in result.values}
    for key in ("window_open", "lower_governed_by", "upper_governed_by", "collapse_basis", "stress_regime",
                "mud_weight_check"):
        if key in result.values:
            results[key] = {"value": result.values[key]}
    results["warnings"] = {"value": list(result.warnings)}
    results["label"] = {"value": LABEL}
    return inputs, results


def save_case(db, result: EngineeringResult, *, name: str, well_id: Optional[int], wellbore_id: Optional[int] = None,
              user_id: Optional[int] = None, note: str = "") -> Dict[str, Any]:
    """Store an immutable case in the shared calculation history (bound to the well; never recalculated later)."""
    from core import calculation_cases as cc

    if well_id is None:
        raise ValueError("select a well first: a wellbore stability case belongs to one well")
    inputs, results = case_payload(result)
    return cc.save_case(db, calculator=CALCULATOR, name=name, inputs=inputs, results=results, method=METHOD_ID,
                        method_version=METHOD_VERSION, well_id=well_id, wellbore_id=wellbore_id, user_id=user_id,
                        note=note)


def save_rerun(db, source_case_id: int, inputs: Mapping[str, Any], outcome: Mapping[str, Any], *,
               well_id: Optional[int], wellbore_id: Optional[int], name: str,
               user_id: Optional[int] = None) -> Dict[str, Any]:
    """Store a verified re-run as a NEW case linked ``rerun_of`` the original (same frozen inputs and version)."""
    from core import calculation_cases as cc

    if outcome.get("status") not in ("MATCH", "DIFFERENT"):
        raise ValueError(f"Nothing to store: re-run status {outcome.get('status')}.")
    version = outcome.get("replayed_version") or METHOD_VERSION
    profile = is_profile_case(inputs)
    fresh = evaluate_profile(_profile_rows(inputs)) if profile else evaluate(inputs)
    _inputs, results = profile_case_payload(fresh) if profile else case_payload(fresh)
    return cc.save_case(
        db, calculator=PROFILE_CALCULATOR if profile else CALCULATOR, name=f"{name} (re-run)", inputs=dict(inputs), results=results, method=METHOD_ID,
        method_version=version, well_id=well_id, wellbore_id=wellbore_id, user_id=user_id,
        note=f"{LABEL}; re-run of case #{source_case_id}: {outcome['status']}",
        source_link={"link_type": "rerun_of", "source_table": "calculation_cases", "source_id": source_case_id,
                     "source_method": METHOD_ID, "source_method_version": version, "recalc_method": METHOD_ID,
                     "recalc_method_version": version, "verification_status": outcome["status"],
                     "method_changed": False})


def verify_case(inputs: Mapping[str, Any], results: Mapping[str, Any], version: str) -> Dict[str, Any]:
    """Calc History re-check: repeat the evaluation from the frozen inputs and compare (nothing is written)."""
    if is_profile_case(inputs):
        return verify_profile_case(inputs, results, version)
    blank = {"method_matches": None, "current_method": f"{METHOD_ID} {METHOD_VERSION}", "values": {},
             "differences": [], "not_compared": []}
    if version not in SUPPORTED_VERSIONS:
        return {**blank, "status": "NOT_REPRODUCIBLE", "detail": f"method version {version!r} is not available"}
    if not isinstance(inputs, Mapping) or not isinstance(results, Mapping):
        return {**blank, "status": "UNREADABLE", "detail": "the stored case is not a wellbore stability payload"}
    fresh = evaluate(inputs)
    if not fresh.success:
        return {**blank, "status": "UNREADABLE", "detail": fresh.error}
    differences, not_compared = [], []
    for key in RESULT_KEYS:
        if key not in results and key not in fresh.values:
            continue
        stored = (results.get(key) or {}).get("value") if key in results else "missing"
        current = fresh.values.get(key)
        if stored is None and current is None:
            continue
        if not isinstance(stored, (int, float)) or not isinstance(current, (int, float)) \
                or abs(stored - current) > VALUE_TOLERANCE:
            differences.append({"field_id": key, "stored": stored, "current": current})
    for key in results:
        if key not in RESULT_KEYS and key not in ("window_open", "lower_governed_by", "upper_governed_by",
                                                  "collapse_basis", "stress_regime", "mud_weight_check",
                                                  "warnings", "label"):
            not_compared.append(key)
    detail = f"{len(differences)} field(s) differ" if differences else "evaluation repeated from the frozen inputs"
    return {"status": "DIFFERENT" if differences else "MATCH", "method_matches": True,
            "current_method": f"{METHOD_ID} {METHOD_VERSION}", "detail": f"{detail}. {LABEL}.",
            "values": {k: v for k, v in fresh.values.items() if isinstance(v, (int, float)) and v is not None},
            "differences": differences, "not_compared": not_compared, "replayed_version": version}


# ------------------------------------------------------------------------------------------- depth profile
PROFILE_CALCULATOR = "Planning › Wellbore Stability (depth profile)"
PROFILE_KEY = "profile_rows"
MAX_PROFILE_ROWS = 500
PROFILE_POINT_KEYS = ("tvd_m", "pore_pressure_sg", "collapse_sg", "tensile_initiation_sg", "shmin_sg",
                      "window_lower_sg", "window_upper_sg", "mud_weight_sg")


def evaluate_profile(rows) -> EngineeringResult:
    """The same single-depth method at every row (one depth each), in increasing TVD.

    Each row is evaluated on its own; a row with a missing or invalid input is reported by number with its reason
    and is NOT plotted or interpolated (nothing is filled in). The profile succeeds when at least one row does.
    Values: ``points`` (per evaluated row: TVD and the SG limits), ``row_status`` (every row: OK / MISSING /
    INVALID with the message), ``no_window_tvd`` (depths without a window), ``narrowest`` (the evaluated depth with
    the smallest open window, upper - lower in SG) and ``mud_weight_outside`` (depths where the planned mud weight
    is outside the window, with the classification).
    """
    from core.engineering.result import EngineeringResult as _Result

    rows = [dict(r) for r in (rows or [])]
    meta = {"method_id": METHOD_ID, "method_version": METHOD_VERSION, "label": LABEL, "inputs": {PROFILE_KEY: rows},
            "units": {k: u for k, _l, u in INPUT_FIELDS + OPTIONAL_FIELDS}}
    if not rows:
        return _Result(success=False, error="MISSING_INPUT: profile_rows", validation_status="missing_input",
                       scope="PARTIAL", method=METHOD_ID, metadata=meta)
    if len(rows) > MAX_PROFILE_ROWS:
        return _Result(success=False, error=f"INVALID_INPUT: at most {MAX_PROFILE_ROWS} depths per profile",
                       validation_status="error", scope=SCOPE, method=METHOD_ID, metadata=meta)
    results = [evaluate(r) for r in rows]
    tvds = [parse_inputs(raw).tvd_m if r.success else None for r, raw in zip(results, rows)]
    known = [t for t in tvds if t is not None]
    if any(b <= a for a, b in zip(known, known[1:])):
        return _Result(success=False, error="INVALID_INPUT: TVD must increase strictly from row to row",
                       validation_status="error", scope=SCOPE, method=METHOD_ID, metadata=meta)
    status, points, warnings = [], [], []
    for number, (res, tvd) in enumerate(zip(results, tvds), 1):
        if not res.success:
            kind = "MISSING" if res.validation_status == "missing_input" else "INVALID"
            message = res.error.split(":", 1)[1].strip()
            status.append({"row": number, "status": kind, "message": message})
            warnings.append(f"Row {number}: {kind} {message} - not evaluated, not plotted.")
            continue
        status.append({"row": number, "status": "OK", "message": ""})
        point = {k: res.values.get(k) for k in PROFILE_POINT_KEYS if k != "tvd_m"}
        point.update(tvd_m=tvd, window_open=res.values["window_open"], row=number,
                     lower_governed_by=res.values["lower_governed_by"],
                     upper_governed_by=res.values["upper_governed_by"],
                     mud_weight_check=res.values.get("mud_weight_check"))
        points.append(point)
    if not points:
        return _Result(success=False, error="INVALID_INPUT: no row could be evaluated", validation_status="error",
                       scope=SCOPE, method=METHOD_ID, metadata=meta, values={"row_status": status},
                       warnings=warnings)
    no_window = [p["tvd_m"] for p in points if not p["window_open"]]
    if no_window:
        warnings.append("NO MUD-WEIGHT WINDOW at TVD " + ", ".join(f"{t:g}" for t in no_window) + " m.")
    open_points = [p for p in points if p["window_open"]]
    narrowest = min(open_points, key=lambda p: p["window_upper_sg"] - p["window_lower_sg"], default=None)
    outside = [{"tvd_m": p["tvd_m"], "check": p["mud_weight_check"]} for p in points
               if p.get("mud_weight_check") not in (None, "inside the window")]
    for item in outside:
        warnings.append(f"Planned mud weight at TVD {item['tvd_m']:g} m: {item['check']}.")
    values = {"points": points, "row_status": status, "no_window_tvd": no_window, "mud_weight_outside": outside,
              "narrowest": None if narrowest is None else
              {"tvd_m": narrowest["tvd_m"], "lower_sg": narrowest["window_lower_sg"],
               "upper_sg": narrowest["window_upper_sg"],
               "width_sg": narrowest["window_upper_sg"] - narrowest["window_lower_sg"]},
              "evaluated": len(points), "rows": len(rows)}
    return ok(values=values, unit="SG", method=METHOD_ID, assumptions=list(ASSUMPTIONS) + [
        "Profile: each depth is evaluated independently; nothing is interpolated between or filled in for rows."],
        warnings=warnings, metadata=meta, scope=SCOPE,
        formula="single-depth method applied at each row (see evaluate)")


def profile_case_payload(result: EngineeringResult) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    if not result.success:
        raise ValueError("only a successful evaluation can be saved")
    rows = result.metadata["inputs"][PROFILE_KEY]
    inputs = {PROFILE_KEY: {"label": "Depth profile rows", "value": rows}}
    results = {"points": {"value": result.values["points"]}, "row_status": {"value": result.values["row_status"]},
               "no_window_tvd": {"value": result.values["no_window_tvd"]},
               "narrowest": {"value": result.values["narrowest"]},
               "warnings": {"value": list(result.warnings)}, "label": {"value": LABEL}}
    return inputs, results


def save_profile_case(db, result: EngineeringResult, *, name: str, well_id: Optional[int],
                      wellbore_id: Optional[int] = None, user_id: Optional[int] = None,
                      note: str = "") -> Dict[str, Any]:
    from core import calculation_cases as cc

    if well_id is None:
        raise ValueError("select a well first: a wellbore stability case belongs to one well")
    inputs, results = profile_case_payload(result)
    return cc.save_case(db, calculator=PROFILE_CALCULATOR, name=name, inputs=inputs, results=results,
                        method=METHOD_ID, method_version=METHOD_VERSION, well_id=well_id, wellbore_id=wellbore_id,
                        user_id=user_id, note=note)


def _profile_rows(inputs: Mapping[str, Any]):
    entry = inputs.get(PROFILE_KEY) if isinstance(inputs, Mapping) else None
    value = entry.get("value") if isinstance(entry, Mapping) else None
    return value if isinstance(value, list) else None


def verify_profile_case(inputs: Mapping[str, Any], results: Mapping[str, Any], version: str) -> Dict[str, Any]:
    """Re-check a stored depth profile: every point repeated from the frozen rows and compared (nothing written)."""
    blank = {"method_matches": None, "current_method": f"{METHOD_ID} {METHOD_VERSION}", "values": {},
             "differences": [], "not_compared": []}
    if version not in SUPPORTED_VERSIONS:
        return {**blank, "status": "NOT_REPRODUCIBLE", "detail": f"method version {version!r} is not available"}
    rows = _profile_rows(inputs)
    stored = ((results or {}).get("points") or {}).get("value") if isinstance(results, Mapping) else None
    if rows is None or not isinstance(stored, list):
        return {**blank, "status": "UNREADABLE", "detail": "the stored case is not a depth-profile payload"}
    fresh = evaluate_profile(rows)
    if not fresh.success:
        return {**blank, "status": "UNREADABLE", "detail": fresh.error}
    differences = []
    current = fresh.values["points"]
    if len(current) != len(stored):
        differences.append({"field_id": "points", "stored": len(stored), "current": len(current)})
    for old, new in zip(stored, current):
        for key in PROFILE_POINT_KEYS:
            a, b = old.get(key), new.get(key)
            if a is None and b is None:
                continue
            if not isinstance(a, (int, float)) or not isinstance(b, (int, float)) or abs(a - b) > VALUE_TOLERANCE:
                differences.append({"field_id": f"TVD {new.get('tvd_m')}: {key}", "stored": a, "current": b})
    detail = f"{len(differences)} field(s) differ" if differences else \
        f"{len(current)} depth(s) repeated from the frozen rows"
    return {"status": "DIFFERENT" if differences else "MATCH", "method_matches": True,
            "current_method": f"{METHOD_ID} {METHOD_VERSION}", "detail": f"{detail}. {LABEL}.",
            "values": {"evaluated": fresh.values["evaluated"]}, "differences": differences, "not_compared": [],
            "replayed_version": version}


def is_profile_case(inputs: Mapping[str, Any]) -> bool:
    return _profile_rows(inputs) is not None
