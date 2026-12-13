"""M627-M636: laminar axial flow of a Herschel-Bulkley fluid in an ECCENTRIC annulus (stationary walls), numerical.

Separate method id and version. M416 (slot) and M538 (exact concentric) are unchanged. Krishna et al. 2025 (EPJ Plus
140:1115) was reproduced and NOT adopted (M609 register, findings K1-K7); this module is a first-principles solution of
the generalised-Newtonian momentum equation over the true eccentric cross-section, written here. Method references
for the formulation only (nothing copied): bipolar-coordinate treatment of eccentric annuli (Haciislamoglu &
Langlinais 1990; Escudier et al. 2002), and the classical exact Newtonian eccentric-annulus flow rate (Piercy, Hooper
& Winny 1933), which the tests re-derive independently as a limit.

SCREENING. Laminar only, isothermal, incompressible, fully developed; stationary inner pipe (no rotation, no axial
movement); smooth walls; no tool joints, cuttings or washouts. The yield stress is REGULARISED (Papanastasiou), so
unyielded regions are approximated by a very viscous fluid: plug boundaries are not resolved sharply, and the result
carries a numerical error estimate (mesh Richardson difference) that is reported with every value.

Formulation. Outer radius R2, inner radius R1, centre offset e = E (R2 - R1), 0 < E < 1. Bipolar coordinates
(xi, eta) with foci at +-c: x = c sinh xi / (cosh xi - cos eta), y = c sin eta / (cosh xi - cos eta). With
F = (R2^2 - R1^2 + e^2) / (2 e), c = sqrt(F^2 - R2^2), the outer wall is xi_o = asinh(c / R2) and the inner wall is
xi_i = asinh(c / R1) (xi_i > xi_o); the narrow gap lies at eta = pi. The map is conformal with scale factor
h = c / (cosh xi - cos eta), so the axial momentum balance div(mu grad u) = -G becomes
d/dxi (mu du/dxi) + d/deta (mu du/deta) = -G h^2, with shear rate |grad u| = sqrt(u_xi^2 + u_eta^2) / h.
Boundary conditions: u = 0 on both walls; symmetry du/deta = 0 at eta = 0 and pi (half domain).
Viscosity (Papanastasiou-regularised HB): mu = K g^(n-1) + tau0 (1 - exp(-m g)) / g, g floored at 1e-9 g_ref,
m = M_REG / g_ref, g_ref = 8 V / Dh.

Numerics. Finite volumes on a uniform (xi, eta) grid (vertex-centred in xi, cell-centred in eta); the shear rate and
the viscosity are evaluated directly on each face; the linear system for a frozen viscosity is solved exactly by a
block-tridiagonal (eta-block) elimination. The declared flow rate is imposed inside the Picard loop: for a frozen
viscosity u is linear in G, so each iteration solves with G = 1 and rescales G = Q / Q(1). The Picard map is
accelerated by Anderson mixing (depth ANDERSON_DEPTH; plain Picard is ~5-10x slower at high Bingham numbers and gives
the same result to ~1e-9); non-convergence within PICARD_ITER steps -> NOT ASSESSED. Q = 2 int int u h^2 dxi deta.
Two grids (COARSE, FINE; ratio 1.5) give a Richardson extrapolated gradient (second order assumed). The reported
numerical error estimate is |G_fine - G_extrapolated| / G, i.e. the estimated error of the FINE grid; it is a
conservative bound for the extrapolated value that is shown (M632 evidence: Newtonian true error 100-1000x smaller;
for strongly plastic fluids, where the observed order falls towards 1, a third grid moved the extrapolated value by
less than the estimate). Estimate > ERROR_LIMIT -> NOT ASSESSED. Plug-dominated flow (Bingham number
Bn = tau0 / (K g_ref^n) > BN_MAX) is NOT ASSESSED: the regularised Picard iteration stops converging there (M632
sweep: first failure at Bn ~ 45). The regularisation error (M_REG) is not part of the estimate; the M632 study shows
4e-5 between M_REG = 1e3 and 1e4 for a typical mud.

Laminar check: the same declared band as M538 (Founargiotakis, Kelessidis & Maglione 2008, Re1 = 3250 - 1150 n') with
the slot-equivalent Re_G = 12 rho V^2 / tau_w, tau_w = G Dh / 4 from the ECCENTRIC gradient (lower than concentric, so
Re_G is higher, i.e. the check is stricter than for the concentric annulus); n' is taken from the exact concentric
solution (M538) at the same flow (stated approximation). Re_G >= Re1 -> NOT ASSESSED.

Every input is declared (missing -> NOT ASSESSED); non-finite, negative or inconsistent values are refused. E = 0 is
refused here (use M538, the exact concentric solution); 0 < E < E_RANGE[0] and E > E_RANGE[1] are NOT ASSESSED.
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

import numpy as np

from core import hydraulics_hb_annulus_exact as ex
from core.hydraulics_hb_annulus_exact import KGM3_PER_PPG, M3S_PER_GPM, M_PER_FT, M_PER_IN, PA_PER_HB_UNIT, PA_PER_PSI

METHOD_ID = "m627.hb_annulus_eccentric"
METHOD_VERSION = "M627 Herschel-Bulkley eccentric annulus laminar, bipolar FV + Richardson v1"
CALCULATOR = "Annular pressure loss (Herschel-Bulkley eccentric annulus, laminar, numerical)"
LABEL = ("SCREENING - laminar friction loss of a Herschel-Bulkley fluid in an ECCENTRIC annulus, numerical solution "
         "of the momentum balance (bipolar finite volumes, regularised yield stress, Richardson error estimate "
         "reported); laminar only; stationary pipe (no rotation or movement); not API RP 13D; not validated "
         "against measurements")
COMPUTED, NOT_ASSESSED = "COMPUTED", "NOT ASSESSED"
LAMINAR, NO_FLOW = "LAMINAR", "NO FLOW"

N_RANGE = (0.2, 1.0)
KAPPA_RANGE = (0.2, 0.9)
E_RANGE = (0.01, 0.95)
COARSE, FINE = (32, 96), (48, 144)
M_REG = 1.0e3
OMEGA = 1.0                       # viscosity relaxation (1 = none; Anderson mixing provides the damping)
ANDERSON_DEPTH = 5
PICARD_ITER = 800
PICARD_TOL = 1e-7                 # relative change of G between iterations (G jitters ~1e-8 at n = 0.1)
ERROR_LIMIT = 2e-2                # conservative relative error estimate above which no value is shown
BN_MAX = 30.0                     # Bingham number tau0 / (K g_ref^n) above which the solver is not qualified

FIELDS: Tuple[Tuple[str, str, bool], ...] = (
    ("hole_id_in", "in", True), ("pipe_od_in", "in", True), ("eccentricity_ratio", "", True),
    ("length_ft", "ft", True), ("flow_rate_gpm", "gpm", True), ("density_ppg", "ppg", True),
    ("tau0_lbf_100ft2", "lbf/100ft²", True), ("k_lbf_sn_100ft2", "lbf·sⁿ/100ft²", True), ("n_index", "", True),
)
UNITS = {key: unit for key, unit, _required in FIELDS}


class EccentricError(ValueError):
    """Inputs that cannot be evaluated (the message says why)."""


class IntegrityError(ValueError):
    """A frozen snapshot fails its SHA-256 check."""


def _number(value: Any, key: str) -> Optional[float]:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool):
        raise EccentricError(f"{key} must be a number")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise EccentricError(f"{key} {value!r} is not a number") from exc
    if not math.isfinite(number):
        raise EccentricError(f"{key} must be finite")
    return number


def freeze(inputs: Mapping[str, Any]) -> Dict[str, Any]:
    unknown = set(inputs) - set(UNITS)
    if unknown:
        raise EccentricError(f"unknown input(s): {', '.join(sorted(unknown))}")
    return {key: _number(inputs.get(key), key) for key, _u, _r in FIELDS}


def inputs_sha256(frozen: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(dict(frozen), sort_keys=True, separators=(",", ":")).encode()).hexdigest()


# ---- physics (SI) ---------------------------------------------------------------------------------------------------
def bipolar(r1: float, r2: float, e: float) -> Tuple[float, float, float]:
    """(c, xi_outer, xi_inner) for an inner circle R1 offset by e inside an outer circle R2."""
    f = (r2 * r2 - r1 * r1 + e * e) / (2.0 * e)
    c = math.sqrt(f * f - r2 * r2)
    return c, math.asinh(c / r2), math.asinh(c / r1)


def papanastasiou(tau0: float, k: float, n: float, m: float, g_floor: float) -> Callable:
    def viscosity(gamma):
        gamma = np.maximum(gamma, g_floor)
        return k * gamma ** (n - 1.0) + tau0 * (-np.expm1(-m * gamma)) / gamma

    return viscosity


def face_shear_rates(u: np.ndarray, dx: float, dy: float, h_xf: np.ndarray, h_yf: np.ndarray
                     ) -> Tuple[np.ndarray, np.ndarray]:
    """|grad u| on the xi-faces (ny, nx) and the interior eta-faces (ny - 1, nx + 1); u is symmetric in eta."""
    padded = np.vstack([u[:1], u, u[-1:]])
    u_eta = (padded[2:] - padded[:-2]) / (2.0 * dy)
    u_xi = np.zeros_like(u)
    u_xi[:, 1:-1] = (u[:, 2:] - u[:, :-2]) / (2.0 * dx)
    u_xi[:, 0] = (-3.0 * u[:, 0] + 4.0 * u[:, 1] - u[:, 2]) / (2.0 * dx)
    u_xi[:, -1] = (3.0 * u[:, -1] - 4.0 * u[:, -2] + u[:, -3]) / (2.0 * dx)
    gam_x = np.sqrt(((u[:, 1:] - u[:, :-1]) / dx) ** 2 + (0.5 * (u_eta[:, 1:] + u_eta[:, :-1])) ** 2) / h_xf
    gam_y = np.sqrt(((u[1:] - u[:-1]) / dy) ** 2 + (0.5 * (u_xi[1:] + u_xi[:-1])) ** 2) / h_yf
    return gam_x, gam_y


def solve_flow(q_target: float, r1: float, r2: float, e: float, viscosity: Callable,
               grid: Tuple[int, int]) -> Dict[str, float]:
    """Gradient G (Pa/m) that drives q_target (m3/s) on one grid, by Picard iteration with G imposed through Q."""
    nx, ny = grid
    c, xo, xi = bipolar(r1, r2, e)
    xs = np.linspace(xo, xi, nx + 1)
    dx = xs[1] - xs[0]
    dy = math.pi / ny
    ys = (np.arange(ny) + 0.5) * dy
    xx, yy = np.meshgrid(xs, ys, indexing="xy")                       # (ny, nx + 1)
    h = c / (np.cosh(xx) - np.cos(yy))
    h_xf = c / (np.cosh(0.5 * (xx[:, 1:] + xx[:, :-1])) - np.cos(yy[:, 1:]))
    h_yf = c / (np.cosh(xx[1:]) - np.cos(0.5 * (yy[1:] + yy[:-1])))
    unit_rhs = h[:, 1:-1] ** 2
    weight = 2.0 * dx * dy * h ** 2
    m = nx - 1
    u = np.zeros((ny, nx + 1))
    mu_x = mu_y = None
    g = q_old = None
    history_u: List[np.ndarray] = []
    history_f: List[np.ndarray] = []
    for iteration in range(1, PICARD_ITER + 1):
        gam_x, gam_y = face_shear_rates(u, dx, dy, h_xf, h_yf)
        new_x, new_y = viscosity(gam_x), viscosity(gam_y)
        mu_x = new_x if mu_x is None else mu_x ** (1.0 - OMEGA) * new_x ** OMEGA
        mu_y = new_y if mu_y is None else mu_y ** (1.0 - OMEGA) * new_y ** OMEGA
        a_w, a_e = mu_x[:, :-1] / dx ** 2, mu_x[:, 1:] / dx ** 2
        a_s, a_n = np.zeros((ny, m)), np.zeros((ny, m))
        a_s[1:] = mu_y[:, 1:-1] / dy ** 2
        a_n[:-1] = mu_y[:, 1:-1] / dy ** 2
        diag = a_w + a_e + a_s + a_n
        inverses: List[np.ndarray] = []
        partial: List[np.ndarray] = []
        for i in range(ny):
            block = np.diag(diag[i]) - np.diag(a_e[i, :-1], 1) - np.diag(a_w[i, 1:], -1)
            rhs = unit_rhs[i].copy()
            if i > 0:
                block -= (a_s[i][:, None] * inverses[-1]) * a_n[i - 1][None, :]
                rhs += a_s[i] * partial[-1]
            inverse = np.linalg.inv(block)
            inverses.append(inverse)
            partial.append(inverse @ rhs)
        sol = np.zeros((ny, m))
        sol[-1] = partial[-1]
        for i in range(ny - 2, -1, -1):
            sol[i] = partial[i] + inverses[i] @ (a_n[i] * sol[i + 1])
        u_unit = np.zeros_like(u)
        u_unit[:, 1:-1] = sol
        q_unit = float(np.sum(u_unit * weight))
        g = q_target / q_unit
        u_new = g * u_unit
        if ANDERSON_DEPTH and iteration > 1:
            u_new = _anderson(u, u_new, history_u, history_f)
        change = float(np.max(np.abs(u_new - u))) / max(float(np.max(np.abs(u_new))), 1e-300)
        u = u_new
        if q_old is not None and abs(g - q_old) <= PICARD_TOL * g and change < 1e-8:
            return {"g": g, "iterations": iteration, "u_max": float(np.max(u))}
        q_old = g
    raise EccentricError(f"the Picard iteration did not converge in {PICARD_ITER} steps")


def _anderson(u: np.ndarray, mapped: np.ndarray, history_u: List[np.ndarray], history_f: List[np.ndarray]
              ) -> np.ndarray:
    """Anderson (type II) mixing of the Picard map: least-squares combination of the last ANDERSON_DEPTH steps."""
    residual = (mapped - u).ravel()
    history_u.append(mapped.ravel().copy())
    history_f.append(residual.copy())
    if len(history_f) > ANDERSON_DEPTH + 1:
        history_u.pop(0)
        history_f.pop(0)
    if len(history_f) < 2:
        return mapped
    d_f = np.diff(np.array(history_f), axis=0).T
    d_u = np.diff(np.array(history_u), axis=0).T
    gamma = np.linalg.lstsq(d_f, residual, rcond=None)[0]
    mixed = (mapped.ravel() - d_u @ gamma).reshape(u.shape)
    if not np.all(np.isfinite(mixed)):
        history_u.clear()
        history_f.clear()
        return mapped
    mixed[:, 0] = 0.0
    mixed[:, -1] = 0.0
    return mixed


def eccentric_gradient(q: float, r1: float, r2: float, e: float, tau0: float, k: float, n: float
                       ) -> Dict[str, float]:
    """Richardson-extrapolated G (Pa/m) from the COARSE and FINE grids, with the numerical error estimate."""
    area = math.pi * (r2 * r2 - r1 * r1)
    g_ref = 8.0 * (q / area) / (2.0 * (r2 - r1))
    visc = papanastasiou(tau0, k, n, M_REG / g_ref, 1e-9 * g_ref)
    coarse = solve_flow(q, r1, r2, e, visc, COARSE)
    fine = solve_flow(q, r1, r2, e, visc, FINE)
    ratio = (FINE[0] / COARSE[0]) ** 2
    g = fine["g"] + (fine["g"] - coarse["g"]) / (ratio - 1.0)
    return {"g": g, "g_fine": fine["g"], "g_coarse": coarse["g"], "error_estimate": abs(fine["g"] - g) / g,
            "iterations": coarse["iterations"] + fine["iterations"]}


# ---- evaluation ------------------------------------------------------------------------------------------------------
def evaluate(inputs: Mapping[str, Any]) -> Dict[str, Any]:
    v = freeze(inputs)
    base = {"label": LABEL, "inputs": v, "inputs_sha256": inputs_sha256(v), "method_version": METHOD_VERSION}
    missing = [key for key, _u, required in FIELDS if required and v[key] is None]
    if missing:
        return {"status": NOT_ASSESSED, "reason": f"missing: {', '.join(missing)}", **base}
    do, di, ecc = v["hole_id_in"], v["pipe_od_in"], v["eccentricity_ratio"]
    if di <= 0 or do <= 0:
        raise EccentricError("hole ID and pipe OD must be > 0")
    if do <= di:
        raise EccentricError("the hole / casing ID must exceed the pipe OD")
    for key in ("length_ft", "density_ppg", "k_lbf_sn_100ft2"):
        if v[key] <= 0:
            raise EccentricError(f"{key} must be > 0")
    for key in ("flow_rate_gpm", "tau0_lbf_100ft2"):
        if v[key] < 0:
            raise EccentricError(f"{key} cannot be negative")
    if not 0.0 <= ecc < 1.0:
        raise EccentricError("the eccentricity ratio e / (R2 - R1) must be in [0, 1) (1 = pipe touching the wall)")
    if ecc == 0.0:
        return {"status": NOT_ASSESSED, "reason": "concentric (E = 0): use m538.hb_annulus_exact, the exact "
                                                  "concentric solution", **base}
    if not E_RANGE[0] <= ecc <= E_RANGE[1]:
        return {"status": NOT_ASSESSED, "reason": f"eccentricity ratio {ecc:g} outside the qualified "
                                                  f"{E_RANGE[0]:g}-{E_RANGE[1]:g}", **base}
    n = v["n_index"]
    if not N_RANGE[0] <= n <= N_RANGE[1]:
        return {"status": NOT_ASSESSED, "reason": f"flow index n {n:g} outside the supported {N_RANGE[0]:g}-"
                                                  f"{N_RANGE[1]:g} (no shear-thickening, no extrapolation)", **base}
    kappa = di / do
    if not KAPPA_RANGE[0] <= kappa <= KAPPA_RANGE[1]:
        return {"status": NOT_ASSESSED, "reason": f"diameter ratio {kappa:.4f} outside the qualified "
                                                  f"{KAPPA_RANGE[0]:g}-{KAPPA_RANGE[1]:g}", **base}
    r2, r1 = do * M_PER_IN / 2.0, di * M_PER_IN / 2.0
    dh = (do - di) * M_PER_IN
    area = math.pi * (r2 * r2 - r1 * r1)
    length = v["length_ft"] * M_PER_FT
    rho = v["density_ppg"] * KGM3_PER_PPG
    tau0 = v["tau0_lbf_100ft2"] * PA_PER_HB_UNIT
    k = v["k_lbf_sn_100ft2"] * PA_PER_HB_UNIT
    q = v["flow_rate_gpm"] * M3S_PER_GPM
    vel = q / area
    common = {"kappa": kappa, "eccentricity_ratio": ecc, "hydraulic_diameter_in": do - di,
              "velocity_ft_min": vel / M_PER_FT * 60.0}
    if q == 0.0:
        return {"status": COMPUTED, **base, **common, "regime": NO_FLOW, "pressure_loss_psi": 0.0,
                "gradient_psi_ft": 0.0, "concentric_pressure_loss_psi": 0.0, "eccentric_to_concentric": None,
                "error_estimate": 0.0, "re_generalised": None, "re1": None, "n_prime_concentric": None,
                "picard_iterations": 0, "warnings": [],
                "reason": "no flow: no frictional loss (the yield onset is not reported for the eccentric annulus)"}
    concentric = ex.evaluate({key: v[key] for key in ex.UNITS})
    n_prime = concentric.get("n_prime")
    if n_prime is None:
        return {"status": NOT_ASSESSED, **base, **common,
                "reason": f"the concentric reference (M538) is not available: {concentric.get('reason')}"}
    bingham = tau0 / (k * (8.0 * vel / dh) ** n)
    common["bingham_number"] = bingham
    if bingham > BN_MAX:
        return {"status": NOT_ASSESSED, **base, **common,
                "reason": f"Bingham number {bingham:.1f} > {BN_MAX:g}: plug-dominated flow, the regularised solver "
                          "is not qualified there"}
    try:
        sol = eccentric_gradient(q, r1, r2, ecc * (r2 - r1), tau0, k, n)
    except EccentricError as exc:
        return {"status": NOT_ASSESSED, **base, **common, "reason": f"numerical solution failed: {exc}"}
    if sol["error_estimate"] > ERROR_LIMIT:
        return {"status": NOT_ASSESSED, **base, **common, "error_estimate": sol["error_estimate"],
                "reason": f"numerical error estimate {sol['error_estimate']:.2e} > {ERROR_LIMIT:g}: no value shown"}
    g = sol["g"]
    tau_w = g * dh / 4.0
    re = 12.0 * rho * vel ** 2 / tau_w
    re1 = 3250.0 - 1150.0 * n_prime
    if re >= re1:
        return {"status": NOT_ASSESSED, **base, **common, "re_generalised": re, "re1": re1,
                "n_prime_concentric": n_prime,
                "reason": f"Re_G {re:.0f} >= Re1 {re1:.0f} (Founargiotakis 2008 band): this method is laminar only "
                          "and does not extrapolate"}
    loss = g * length / PA_PER_PSI
    conc_loss = concentric["pressure_loss_psi"]
    return {"status": COMPUTED, **base, **common, "regime": LAMINAR, "pressure_loss_psi": loss,
            "gradient_psi_ft": g * M_PER_FT / PA_PER_PSI, "concentric_pressure_loss_psi": conc_loss,
            "eccentric_to_concentric": loss / conc_loss, "error_estimate": sol["error_estimate"],
            "re_generalised": re, "re1": re1, "n_prime_concentric": n_prime,
            "picard_iterations": sol["iterations"],
            "warnings": ["yield stress regularised (Papanastasiou): plug boundaries are approximate"]
            if tau0 > 0 else [],
            "reason": f"laminar (Re_G {re:.0f} < Re1 {re1:.0f}); numerical eccentric solution, error estimate "
                      f"{sol['error_estimate']:.1e}"}


def summary_lines(result: Mapping[str, Any]) -> List[str]:
    if result.get("status") != COMPUTED:
        return [f"NOT ASSESSED: {result.get('reason')}", LABEL]
    lines = [LABEL, f"Method {METHOD_ID} {METHOD_VERSION}.", f"Regime {result['regime']}: {result['reason']}.",
             f"Mean annular velocity {result['velocity_ft_min']:.1f} ft/min; diameter ratio {result['kappa']:.4f}; "
             f"eccentricity ratio {result['eccentricity_ratio']:.3f}.",
             f"Friction loss {result['pressure_loss_psi']:.2f} psi ({result['gradient_psi_ft']:.6f} psi/ft)."]
    if result["regime"] == LAMINAR:
        lines.append(f"Concentric reference (M538) {result['concentric_pressure_loss_psi']:.2f} psi; eccentric / "
                     f"concentric {result['eccentric_to_concentric']:.4f}.")
    lines.extend(f"WARNING: {w}" for w in result.get("warnings") or [])
    return lines


RESULT_FIELDS = (("regime", ""), ("pressure_loss_psi", "psi"), ("gradient_psi_ft", "psi/ft"),
                 ("velocity_ft_min", "ft/min"), ("concentric_pressure_loss_psi", "psi"),
                 ("eccentric_to_concentric", ""), ("error_estimate", ""), ("re_generalised", ""), ("re1", ""),
                 ("n_prime_concentric", ""), ("bingham_number", ""), ("kappa", ""), ("eccentricity_ratio", ""))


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
                        name=f"HB eccentric annulus {v['hole_id_in']:g} x {v['pipe_od_in']:g} in, E "
                             f"{v['eccentricity_ratio']:g}, {v['flow_rate_gpm']:g} gpm",
                        inputs=inputs, results=results, method=METHOD_ID, method_version=METHOD_VERSION,
                        well_id=well_id, user_id=user_id, note=f"{LABEL}; inputs SHA-256 {result['inputs_sha256']}")


def replay_results(inputs: Mapping[str, Any]) -> Dict[str, Any]:
    values = {key: (inputs.get(key) or {}).get("value") for key in UNITS}
    if inputs_sha256(freeze(values)) != (inputs.get("inputs_sha256") or {}).get("value"):
        raise IntegrityError("the stored HB eccentric-annulus inputs fail their SHA-256 check")
    return case_payload(evaluate(values))[1]
