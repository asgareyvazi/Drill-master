"""M617-M626: steady laminar surge / swab of a Herschel-Bulkley fluid for an OPEN-ENDED string in a CONCENTRIC annulus.

Separate method id and version. ``m420.surge_swab`` (closed-end, Burkhardt effective velocity in the M416 slot model)
is unchanged and is NOT relabelled. Method reference (full text read, M609 register S1): He, Tang, Xiong & Wang 2016,
J. Pet. Sci. Eng. 145:464-472, DOI 10.1016/j.petrol.2016.05.039, Section 2, Eqs (1)-(10): equal surge gradient in the
string bore and the annulus (free surfaces at the top of both), a Herschel-Bulkley (yield-power-law) fluid, no-slip
walls with the inner pipe wall moving at the pipe speed, and the displaced steel volume shared between the bore and
the annulus. No text, table or figure of the paper is copied; the solution below is re-derived here, in an explicit
fixed (earth) frame, because the paper's sign convention is set in a figure that was not read (register section 3).

SCREENING. Steady, laminar, isothermal, incompressible, fully developed; one uniform concentric section (pipe OD,
pipe ID, hole ID, length); no bit-nozzle, float or BHA restriction in the bore (free bore); no tool joints,
eccentricity, rotation, fluid inertia, compressibility, pressure waves or pipe elasticity. With a restricted bore the
real surge lies between this open-ended value and the closed-end value. Validated only against analytical limits and
synthetic cross-checks: NO open-ended measurement was available (experimental validation BLOCKED, register section 4).

Derivation (z up, all velocities in the fixed frame; surge = pipe running in at speed v_p > 0, i.e. pipe velocity
-v_p; G = -dp/dz > 0 is the surge gradient that drives the displaced fluid upward; a = pipe OD / 2, b = hole ID / 2,
c = pipe ID / 2):

* Momentum, fully developed: (1/r) d(r tau)/dr = -G  =>  tau(r) = C / r - G r / 2 (annulus, any real C);
  tau(r) = -G r / 2 (bore, finite on the axis).
* Rheology (odd extension of the HB law): du/dr = sign(tau) ((|tau| - tau0) / K)^(1/n) for |tau| > tau0, else 0
  (unsheared). A plug may sit inside the gap or ride on the moving pipe wall; no plug position is assumed.
* Annulus, no slip u(a) = -v_p and u(b) = 0:  F(C) = -v_p + int_a^b du/dr dr = 0. F is non-decreasing in C, so C is
  found by bracketing (Illinois regula falsi). Integration by parts gives the flow rate without a nested integral:
  Q_an = 2 pi int_a^b u r dr = pi a^2 v_p - pi int_a^b r^2 (du/dr) dr.
* Bore, u(c) = -v_p, plug radius r1 = 2 tau0 / G:  Q_bore = -pi c^2 v_p + pi int_{r1}^{c} r^2 ((G r/2 - tau0)/K)^(1/n) dr.
* Mass balance (fixed frame, the steel entering below a fixed plane displaces fluid upward):
  Q_bore(G) + Q_an(G) = pi (a^2 - c^2) v_p. The left side is increasing in G and negative at G = 0 (both walls drag
  fluid downward), so G is unique and is found by bracketing. Swab (pipe pulled at v_p) is the mirror image: the same
  magnitude of gradient with the opposite sign.
* Closed-end limit (used only for checks, never offered as a result here): Q_an(G) = pi a^2 v_p.
* Integrals: composite Gauss-Legendre (PANELS x NODES per sub-interval), split at every radius where tau = 0 or
  |tau| = tau0, so each piece has a continuous integrand.

Laminar check (source-defined Reynolds number, He et al. 2016 Eqs 13-16, generalised Reynolds number of the
Madlener et al. 2009 form with the Kozicki geometric parameters A_a = 0.5, B_a = 1 for the annulus, which the source
states is valid within 3 % for diameter ratio K_d = OD / hole ID > 0.3, and A_p = 0.25, B_p = 0.75 for the bore):
annular effective velocity v_an = Q_an / A_an + kappa v_p (He Eq 13, clinging factor kappa(K_d); verified in M609
against the Newtonian Couette mean velocity), bore velocity relative to its moving wall v_pi = Q_bore / A_bore + v_p.
Both Reynolds numbers must be below the DECLARED laminar limit (no default); K_d <= 0.3 -> NOT ASSESSED because the
stated geometric parameters do not apply there.

Every input is declared (missing -> NOT ASSESSED); non-finite, negative or inconsistent values are refused.
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

import numpy as np

from core.hydraulics_hb_annulus_exact import KGM3_PER_PPG, M3S_PER_GPM, M_PER_FT, M_PER_IN, PA_PER_HB_UNIT, PA_PER_PSI

METHOD_ID = "m617.surge_swab_open_end"
METHOD_VERSION = "M617 open-ended steady laminar surge/swab, HB, concentric v1"
CALCULATOR = "Surge and swab (open-ended string, steady laminar, concentric)"
LABEL = ("SCREENING - steady laminar surge / swab for an OPEN-ENDED string in one concentric section (He et al. 2016 "
         "method reference, re-derived): equal gradient in bore and annulus, free bore (no nozzle or float loss), "
         "Herschel-Bulkley fluid; no eccentricity, rotation, tool joints, transients or compressibility; validated "
         "against analytical limits only - NOT against open-ended measurements")
COMPUTED, NOT_ASSESSED = "COMPUTED", "NOT ASSESSED"

N_RANGE = (0.1, 1.0)
KD_MIN = 0.3                     # He 2016: A_a ~ 0.5, B_a ~ 1 within 3 % only for K_d > 0.3
PANELS, NODES = 24, 16
ROOT_ITER = 300
REL_TOL = 1e-13
PSI_FT_PER_PPG = KGM3_PER_PPG * 9.80665 * M_PER_FT / PA_PER_PSI           # 0.0519480 psi/ft per ppg

FIELDS: Tuple[Tuple[str, str, bool], ...] = (
    ("trip_speed_ft_min", "ft/min", True), ("hole_id_in", "in", True), ("pipe_od_in", "in", True),
    ("pipe_id_in", "in", True), ("length_ft", "ft", True), ("density_ppg", "ppg", True),
    ("tau0_lbf_100ft2", "lbf/100ft²", True), ("k_lbf_sn_100ft2", "lbf·sⁿ/100ft²", True), ("n_index", "", True),
    ("laminar_re_limit", "", True), ("tvd_ft", "ft", False),
)
UNITS = {key: unit for key, unit, _required in FIELDS}

_GL_X, _GL_W = np.polynomial.legendre.leggauss(NODES)


class OpenEndSurgeError(ValueError):
    """Inputs that cannot be evaluated (the message says why)."""


class IntegrityError(ValueError):
    """A frozen snapshot fails its SHA-256 check."""


def _number(value: Any, key: str) -> Optional[float]:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool):
        raise OpenEndSurgeError(f"{key} must be a number")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise OpenEndSurgeError(f"{key} {value!r} is not a number") from exc
    if not math.isfinite(number):
        raise OpenEndSurgeError(f"{key} must be finite")
    return number


def freeze(inputs: Mapping[str, Any]) -> Dict[str, Any]:
    unknown = set(inputs) - set(UNITS)
    if unknown:
        raise OpenEndSurgeError(f"unknown input(s): {', '.join(sorted(unknown))}")
    return {key: _number(inputs.get(key), key) for key, _u, _r in FIELDS}


def inputs_sha256(frozen: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(dict(frozen), sort_keys=True, separators=(",", ":")).encode()).hexdigest()


# ---- physics (SI) ---------------------------------------------------------------------------------------------------
def _integral(func: Callable, edges: List[float]) -> float:
    """Composite Gauss-Legendre integral of a vectorised ``func`` over consecutive [edges[i], edges[i+1]]."""
    total = 0.0
    for lo, hi in zip(edges, edges[1:]):
        if hi <= lo:
            continue
        knots = np.linspace(lo, hi, PANELS + 1)
        half = 0.5 * (knots[1:] - knots[:-1])
        mid = 0.5 * (knots[1:] + knots[:-1])
        x = (mid[:, None] + half[:, None] * _GL_X[None, :]).ravel()
        w = (half[:, None] * _GL_W[None, :]).ravel()
        total += float(np.dot(w, func(x)))
    return total


def _root(func: Callable[[float], float], lo: float, hi: float) -> float:
    """Root of a non-decreasing ``func`` bracketed by func(lo) <= 0 <= func(hi) (Illinois, bisection safeguard)."""
    f_lo, f_hi = func(lo), func(hi)
    if f_lo == 0.0:
        return lo
    if f_hi == 0.0:
        return hi
    side = 0
    for i in range(ROOT_ITER):
        if i % 4 == 3:
            mid = 0.5 * (lo + hi)                                   # guaranteed halving every fourth step
        else:
            mid = (lo * f_hi - hi * f_lo) / (f_hi - f_lo)
            if not lo < mid < hi:
                mid = 0.5 * (lo + hi)
        f_mid = func(mid)
        if f_mid == 0.0:
            return mid
        if f_mid < 0.0:
            lo, f_lo = mid, f_mid
            if side == -1:
                f_hi *= 0.5
            side = -1
        else:
            hi, f_hi = mid, f_mid
            if side == 1:
                f_lo *= 0.5
            side = 1
        if hi - lo <= REL_TOL * max(abs(lo), abs(hi), 1e-300):
            break
    return 0.5 * (lo + hi)


def _annulus_shear_rate(c_const: float, g: float, tau0: float, k: float, n: float) -> Callable:
    def rate(r):
        tau = c_const / r - 0.5 * g * r
        return np.sign(tau) * np.power(np.maximum(np.abs(tau) - tau0, 0.0) / k, 1.0 / n)

    return rate


def _annulus_edges(c_const: float, g: float, tau0: float, a: float, b: float) -> List[float]:
    """[a, b] split where tau(r) = C / r - G r / 2 equals 0 or +-tau0."""
    cuts = set()
    for s in {0.0, tau0, -tau0}:
        if g > 0.0:
            disc = s * s + 2.0 * g * c_const
            if disc >= 0.0:
                for r in ((-s + math.sqrt(disc)) / g, (-s - math.sqrt(disc)) / g):
                    if a < r < b:
                        cuts.add(r)
        elif s != 0.0:
            r = c_const / s
            if a < r < b:
                cuts.add(r)
    return [a, *sorted(cuts), b]


def annulus_state(g: float, wall_velocity: float, a: float, b: float, tau0: float, k: float, n: float
                  ) -> Dict[str, float]:
    """Annular flow with u(a) = wall_velocity, u(b) = 0 at surge gradient g >= 0: the stress constant C and Q (m3/s)."""
    def mismatch(c_const: float) -> float:
        rate = _annulus_shear_rate(c_const, g, tau0, k, n)
        return wall_velocity + _integral(rate, _annulus_edges(c_const, g, tau0, a, b))

    scale = max(tau0, k * (abs(wall_velocity) / (b - a) + 1e-12) ** n, 0.5 * g * b, 1e-9) * b
    lo, hi = -scale, scale
    while mismatch(lo) > 0.0:
        lo *= 2.0
        if abs(lo) > 1e30:
            raise OpenEndSurgeError("the annular stress constant could not be bracketed")
    while mismatch(hi) < 0.0:
        hi *= 2.0
        if hi > 1e30:
            raise OpenEndSurgeError("the annular stress constant could not be bracketed")
    c_const = _root(mismatch, lo, hi)
    rate = _annulus_shear_rate(c_const, g, tau0, k, n)
    edges = _annulus_edges(c_const, g, tau0, a, b)
    q = -math.pi * a * a * wall_velocity - math.pi * _integral(lambda r: r * r * rate(r), edges)
    return {"c": c_const, "q": q}


def bore_flow_rate(g: float, wall_velocity: float, c: float, tau0: float, k: float, n: float) -> float:
    """Bore flow (m3/s, positive up) with u(c) = wall_velocity at surge gradient g >= 0."""
    base = math.pi * c * c * wall_velocity
    if g <= 0.0:
        return base
    r1 = 2.0 * tau0 / g
    if r1 >= c:
        return base                                                  # whole bore unsheared: it rides with the pipe
    return base + math.pi * _integral(lambda r: r * r * np.power(np.maximum(0.5 * g * r - tau0, 0.0) / k, 1.0 / n),
                                      [r1, c])


def _gradient(target: Callable[[float], float], scale: float) -> float:
    hi = scale
    while target(hi) < 0.0:
        hi *= 2.0
        if hi > 1e15:
            raise OpenEndSurgeError("the surge gradient could not be bracketed")
    return _root(target, 0.0, hi)


def solve_open_end(vp: float, a: float, b: float, c: float, tau0: float, k: float, n: float) -> Dict[str, float]:
    """Open-ended surge gradient G (Pa/m) and the bore / annulus split for pipe speed vp (m/s), SI geometry."""
    displaced = math.pi * (a * a - c * c) * vp

    def balance(g: float) -> float:
        return (bore_flow_rate(g, -vp, c, tau0, k, n) + annulus_state(g, -vp, a, b, tau0, k, n)["q"]) - displaced

    if vp == 0.0:
        return {"g": 0.0, "q_bore": 0.0, "q_annulus": 0.0, "displaced": 0.0}
    scale = max(4.0 * tau0 / (b - a), k * (vp / (b - a)) ** n / (b - a), 1.0)
    g = _gradient(balance, scale)
    q_bore = bore_flow_rate(g, -vp, c, tau0, k, n)
    q_an = annulus_state(g, -vp, a, b, tau0, k, n)["q"]
    return {"g": g, "q_bore": q_bore, "q_annulus": q_an, "displaced": displaced}


def solve_closed_end(vp: float, a: float, b: float, tau0: float, k: float, n: float) -> float:
    """Closed-end limit (checks only): G with Q_an = pi a^2 vp. Not exposed as a result of this method."""
    if vp == 0.0:
        return 0.0
    displaced = math.pi * a * a * vp
    scale = max(4.0 * tau0 / (b - a), k * (vp / (b - a)) ** n / (b - a), 1.0)
    return _gradient(lambda g: annulus_state(g, -vp, a, b, tau0, k, n)["q"] - displaced, scale)


def clinging_factor(kd: float) -> float:
    """He et al. 2016 Eq 13 (equal to the Newtonian concentric Couette mean velocity / pipe speed)."""
    ln = math.log(kd)
    return (1.0 - kd * kd + 2.0 * kd * kd * ln) / (2.0 * (kd * kd - 1.0) * ln)


def generalised_reynolds(rho: float, v: float, dh: float, tau0: float, k: float, n: float, a_geo: float,
                         b_geo: float) -> float:
    """He et al. 2016 Eqs 15-16 (Madlener et al. 2009 form with Kozicki geometric parameters)."""
    if v == 0.0:
        return 0.0
    shear = k * (8.0 * v / dh) ** n
    m = n * shear / (tau0 + shear)
    return rho * v ** (2.0 - n) * dh ** n / ((tau0 / 8.0) * (dh / v) ** n
                                             + k * ((a_geo + b_geo * m) / m) ** n * 8.0 ** (n - 1.0))


# ---- evaluation ------------------------------------------------------------------------------------------------------
def evaluate(inputs: Mapping[str, Any]) -> Dict[str, Any]:
    v = freeze(inputs)
    base = {"label": LABEL, "inputs": v, "inputs_sha256": inputs_sha256(v), "method_version": METHOD_VERSION}
    missing = [key for key, _u, required in FIELDS if required and v[key] is None]
    if missing:
        return {"status": NOT_ASSESSED, "reason": f"missing: {', '.join(missing)}", **base}
    do, dp, dpi = v["hole_id_in"], v["pipe_od_in"], v["pipe_id_in"]
    if do <= 0 or dp <= 0:
        raise OpenEndSurgeError("hole ID and pipe OD must be > 0")
    if do <= dp:
        raise OpenEndSurgeError("the hole / casing ID must exceed the pipe OD")
    if dpi < 0 or dpi >= dp:
        raise OpenEndSurgeError("the pipe ID must be >= 0 and smaller than the pipe OD")
    if dpi == 0:
        return {"status": NOT_ASSESSED, "reason": "pipe ID 0 is a closed (solid) string: not an open-ended case; "
                                                  "use m420.surge_swab for a closed-end string", **base}
    for key in ("length_ft", "density_ppg", "k_lbf_sn_100ft2", "laminar_re_limit"):
        if v[key] <= 0:
            raise OpenEndSurgeError(f"{key} must be > 0")
    for key in ("trip_speed_ft_min", "tau0_lbf_100ft2"):
        if v[key] < 0:
            raise OpenEndSurgeError(f"{key} cannot be negative (the pipe speed is a magnitude)")
    if v["tvd_ft"] is not None and v["tvd_ft"] <= 0:
        raise OpenEndSurgeError("TVD must be > 0 when declared")
    n = v["n_index"]
    if not N_RANGE[0] <= n <= N_RANGE[1]:
        return {"status": NOT_ASSESSED, "reason": f"flow index n {n:g} outside the supported {N_RANGE[0]:g}-"
                                                  f"{N_RANGE[1]:g} (no shear-thickening, no extrapolation)", **base}
    kd = dp / do
    if kd <= KD_MIN:
        return {"status": NOT_ASSESSED, "reason": f"diameter ratio {kd:.4f} <= {KD_MIN:g}: the source's laminar check "
                                                  "(A_a ~ 0.5, B_a ~ 1) is not stated to apply; no regime check, so "
                                                  "no result", **base}
    a, b, c = dp * M_PER_IN / 2.0, do * M_PER_IN / 2.0, dpi * M_PER_IN / 2.0
    vp = v["trip_speed_ft_min"] * M_PER_FT / 60.0
    rho = v["density_ppg"] * KGM3_PER_PPG
    tau0 = v["tau0_lbf_100ft2"] * PA_PER_HB_UNIT
    k = v["k_lbf_sn_100ft2"] * PA_PER_HB_UNIT
    length = v["length_ft"] * M_PER_FT
    sol = solve_open_end(vp, a, b, c, tau0, k, n)
    area_an, area_bore = math.pi * (b * b - a * a), math.pi * c * c
    kappa = clinging_factor(kd)
    v_an = abs(sol["q_annulus"] / area_an + kappa * vp)
    v_pi = abs(sol["q_bore"] / area_bore + vp)
    re_an = generalised_reynolds(rho, v_an, 2.0 * (b - a), tau0, k, n, 0.5, 1.0)
    re_pi = generalised_reynolds(rho, v_pi, 2.0 * c, tau0, k, n, 0.25, 0.75)
    limit = v["laminar_re_limit"]
    common = {"diameter_ratio": kd, "clinging_factor": kappa, "re_annulus": re_an, "re_bore": re_pi,
              "annulus_effective_velocity_ft_min": v_an / M_PER_FT * 60.0,
              "bore_relative_velocity_ft_min": v_pi / M_PER_FT * 60.0}
    if max(re_an, re_pi) >= limit:
        return {"status": NOT_ASSESSED, **base, **common,
                "reason": f"Reynolds number (annulus {re_an:.0f}, bore {re_pi:.0f}) >= the declared laminar limit "
                          f"{limit:g}: this method is laminar only and does not extrapolate"}
    displaced = sol["displaced"]
    dp_psi = sol["g"] * length / PA_PER_PSI
    result = {"status": COMPUTED, **base, **common,
              "surge_gradient_psi_ft": sol["g"] * M_PER_FT / PA_PER_PSI, "surge_pressure_psi": dp_psi,
              "swab_pressure_psi": -dp_psi,
              "displaced_rate_gpm": displaced / M3S_PER_GPM, "annulus_rate_gpm": sol["q_annulus"] / M3S_PER_GPM,
              "bore_rate_gpm": sol["q_bore"] / M3S_PER_GPM,
              "annulus_share": sol["q_annulus"] / displaced if displaced else None,
              "mass_balance_residual_gpm": (sol["q_annulus"] + sol["q_bore"] - displaced) / M3S_PER_GPM,
              "warnings": ["free bore assumed: a bit-nozzle, float or BHA restriction raises the surge towards the "
                           "closed-end value"],
              "reason": f"laminar (annulus Re {re_an:.0f}, bore Re {re_pi:.0f} < declared {limit:g})"}
    if v["tvd_ft"] is not None:
        delta_ppg = dp_psi / (PSI_FT_PER_PPG * v["tvd_ft"])
        result["surge_emw_ppg"] = v["density_ppg"] + delta_ppg
        result["swab_emw_ppg"] = v["density_ppg"] - delta_ppg
    return result


def summary_lines(result: Mapping[str, Any]) -> List[str]:
    if result.get("status") != COMPUTED:
        return [f"NOT ASSESSED: {result.get('reason')}", LABEL]
    lines = [LABEL, f"Method {METHOD_ID} {METHOD_VERSION}.", f"Regime: {result['reason']}.",
             f"Surge +{result['surge_pressure_psi']:.2f} psi / swab {result['swab_pressure_psi']:.2f} psi "
             f"({result['surge_gradient_psi_ft']:.6f} psi/ft).",
             f"Displaced {result['displaced_rate_gpm']:.2f} gpm: annulus {result['annulus_rate_gpm']:.2f} gpm "
             f"({100.0 * result['annulus_share']:.1f} %), bore {result['bore_rate_gpm']:.2f} gpm (positive = "
             "opposite to the pipe motion).",
             f"Diameter ratio {result['diameter_ratio']:.4f}; clinging factor {result['clinging_factor']:.4f}."]
    if "surge_emw_ppg" in result:
        lines.append(f"EMW at the declared TVD: surge {result['surge_emw_ppg']:.3f} ppg, swab "
                     f"{result['swab_emw_ppg']:.3f} ppg.")
    else:
        lines.append("EMW: NOT ENTERED (no TVD declared).")
    lines.extend(f"WARNING: {w}" for w in result.get("warnings") or [])
    return lines


RESULT_FIELDS = (("surge_pressure_psi", "psi"), ("swab_pressure_psi", "psi"), ("surge_gradient_psi_ft", "psi/ft"),
                 ("displaced_rate_gpm", "gpm"), ("annulus_rate_gpm", "gpm"), ("bore_rate_gpm", "gpm"),
                 ("annulus_share", ""), ("mass_balance_residual_gpm", "gpm"), ("re_annulus", ""), ("re_bore", ""),
                 ("diameter_ratio", ""), ("clinging_factor", ""), ("surge_emw_ppg", "ppg"), ("swab_emw_ppg", "ppg"))


def case_payload(result: Mapping[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    v = result["inputs"]
    inputs: Dict[str, Any] = {key: {"value": v[key], "unit": UNITS[key], "label": key,
                                    "source": "DECLARED" if v[key] is not None else "NOT_ENTERED"} for key in UNITS}
    inputs["inputs_sha256"] = {"value": result["inputs_sha256"], "unit": "", "label": "inputs SHA-256"}
    results: Dict[str, Any] = {"status": {"value": result["status"], "label": result.get("reason") or LABEL}}
    if result["status"] == COMPUTED:
        for key, unit in RESULT_FIELDS:
            results[key] = {"value": result.get(key), "unit": unit, "label": key}
        results["warnings"] = {"value": "; ".join(result.get("warnings") or []), "label": "warnings"}
    return inputs, results


def unit_of(key: str) -> str:
    return dict(RESULT_FIELDS).get(key, "")


def save_case(db, result: Mapping[str, Any], *, well_id: Optional[int], user_id: Optional[int] = None):
    from core import calculation_cases as cc

    if result.get("status") != COMPUTED:
        raise ValueError(f"Nothing to store: not computed ({result.get('reason')}).")
    inputs, results = case_payload(result)
    v = result["inputs"]
    return cc.save_case(db, calculator=CALCULATOR,
                        name=f"Open-ended surge {v['pipe_od_in']:g}/{v['pipe_id_in']:g} in in {v['hole_id_in']:g} in, "
                             f"{v['trip_speed_ft_min']:g} ft/min",
                        inputs=inputs, results=results, method=METHOD_ID, method_version=METHOD_VERSION,
                        well_id=well_id, user_id=user_id, note=f"{LABEL}; inputs SHA-256 {result['inputs_sha256']}")


def replay_results(inputs: Mapping[str, Any]) -> Dict[str, Any]:
    values = {key: (inputs.get(key) or {}).get("value") for key in UNITS}
    if inputs_sha256(freeze(values)) != (inputs.get("inputs_sha256") or {}).get("value"):
        raise IntegrityError("the stored open-ended surge inputs fail their SHA-256 check")
    return case_payload(evaluate(values))[1]
