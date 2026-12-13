#!/usr/bin/env python3
"""M632: HB eccentric-annulus laminar benchmark (SYNTHETIC). Expected values never come from the engine.

References computed here:
* N - Newtonian: exact eccentric-annulus flow rate (Piercy, Hooper & Winny 1933 bipolar series, 400 terms).
* X - near-concentric (E = 0.01) HB / PL / Bingham vs ``core.hydraulics_hb_annulus_exact`` (M538, exact concentric);
  the eccentricity effect at E = 0.01 is O(1e-4), so the tolerance is 5e-4.
* P - power law: G(8 Q) / G(Q) = 8^n exactly.
* L - narrow gap (R1/R2 = 0.97): closed-form HB slot flow integrated around the true eccentric gap (lubrication
  limit; the curvature error is O(gap/R)), tolerance 1e-2.
* R - regularisation study: G at M_REG = 1e2, 1e3 (declared) and 1e4 at E = 0.5. Reported; PASS when the declared
  value is within 5e-3 of the 1e4 value (the regularisation error is NOT included in the reported error estimate).
* G - three-grid check (strongly plastic, E = 0.95): the extrapolated value from (COARSE, FINE) is compared with the
  one from (FINE, 72 x 216); PASS when they differ by less than the reported error estimate (conservative bound).
Timings are measured on this machine and reported, not compared.

Usage::

    PYTHONPATH=. python tools/quality/benchmark_m627_hb_eccentric.py [--json OUT]
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def newtonian_series(r1, r2, e, mu, terms=400):
    a, b = r2, r1
    f = (a * a - b * b + e * e) / (2 * e)
    m = math.sqrt(f * f - a * a)
    alpha = 0.5 * math.log((f + m) / (f - m))
    beta = 0.5 * math.log((f - e + m) / (f - e - m))
    tail = sum(k * math.exp(-k * (beta + alpha)) / math.sinh(k * (beta - alpha)) for k in range(1, terms))
    return math.pi / (8 * mu) * (a ** 4 - b ** 4 - 4 * e * e * m * m / (beta - alpha) - 8 * e * e * m * m * tail)


def lubrication_flow(g, r1, r2, e, tau0, k, n, points=721, nodes=4001):
    import numpy as np

    theta = np.linspace(0.0, 2 * np.pi, points)
    gap = np.sqrt(r2 ** 2 - (e * np.sin(theta)) ** 2) - e * np.cos(theta) - r1
    flows = []
    for h in gap:
        half, y0 = h / 2.0, tau0 / g
        if y0 >= half:
            flows.append(0.0)
            continue
        y = np.linspace(0.0, half, nodes)
        edge = ((g * half - tau0) / k) ** ((n + 1) / n)
        u = k / g * n / (n + 1) * (edge - (np.maximum(g * y - tau0, 0.0) / k) ** ((n + 1) / n))
        flows.append(2.0 * np.trapezoid(u, y))
    return float(np.trapezoid(np.array(flows) * (r1 + gap / 2.0), theta))


CASES = {
    "N1 Newtonian 5 / 8.5 in, E 0.3": ("N", 0.0635, 0.108, 0.3, 0.05, 0.01),
    "N2 Newtonian 5 / 8.5 in, E 0.9": ("N", 0.0635, 0.108, 0.9, 0.05, 0.01),
    "N3 Newtonian 3.5 / 6 in, E 0.6": ("N", 0.04445, 0.0762, 0.6, 0.02, 0.004),
    "N4 Newtonian 7 / 12.5 in, E 0.95": ("N", 0.0889, 0.1588, 0.95, 0.01, 0.03),
    "X1 E 0.01 HB vs M538": ("X", 0.0635, 0.108, (5.0, 0.5, 0.6), 0.02),
    "X2 E 0.01 PL vs M538": ("X", 0.0444, 0.0762, (0.0, 0.3, 0.4), 0.006),
    "X3 E 0.01 Bingham vs M538": ("X", 0.0889, 0.1588, (10.0, 0.05, 1.0), 0.04),
    "P1 power-law scale law, E 0.5": ("P", 0.0635, 0.108, (0.3, 0.4), 0.01),
    "L1 narrow-gap HB lubrication, E 0.5": ("L", 0.0970, 0.1000, (2.0, 0.4, 0.6), 0.0015),
}


def run(case):
    from core import hydraulics_hb_annulus_exact as ex
    from core import hydraulics_hb_eccentric as ec

    kind, r1, r2 = case[:3]
    t0 = time.perf_counter()
    if kind == "N":
        _k, _a, _b, ecc, mu, q = case
        e = ecc * (r2 - r1)
        got, expected, tol = ec.eccentric_gradient(q, r1, r2, e, 0.0, mu, 1.0)["g"], q / newtonian_series(
            r1, r2, e, mu), 1e-5
    elif kind == "X":
        _k, _a, _b, (tau0, k, n), q = case
        got = ec.eccentric_gradient(q, r1, r2, 0.01 * (r2 - r1), tau0, k, n)["g"]
        expected, tol = ex.solve_gradient(q, r2, r1 / r2, tau0, k, n), 5e-4
    elif kind == "P":
        _k, _a, _b, (k, n), q = case
        e = 0.5 * (r2 - r1)
        got = ec.eccentric_gradient(8 * q, r1, r2, e, 0.0, k, n)["g"] / ec.eccentric_gradient(q, r1, r2, e, 0.0, k,
                                                                                               n)["g"]
        expected, tol = 8.0 ** n, 1e-8
    else:
        _k, _a, _b, (tau0, k, n), q = case
        e = 0.5 * (r2 - r1)
        got = lubrication_flow(ec.eccentric_gradient(q, r1, r2, e, tau0, k, n)["g"], r1, r2, e, tau0, k, n)
        expected, tol = q, 1e-2
    seconds = time.perf_counter() - t0
    rel = abs(got / expected - 1)
    return {"kind": kind, "expected": expected, "engine": got, "relative_error": rel, "tolerance": tol,
            "pass": rel <= tol, "seconds": seconds}


def regularisation_study():
    from core import hydraulics_hb_eccentric as ec

    r1, r2, tau0, k, n, q = 0.0635, 0.108, 3.83, 0.287, 0.6, 0.02
    declared, rows, t0 = ec.M_REG, {}, time.perf_counter()
    try:
        for m in (1e2, 1e3, 1e4):
            ec.M_REG = m
            rows[f"{m:g}"] = ec.eccentric_gradient(q, r1, r2, 0.5 * (r2 - r1), tau0, k, n)["g"]
    finally:
        ec.M_REG = declared
    rel = abs(rows[f"{declared:g}"] / rows["10000"] - 1)
    return {"g_pa_m": rows, "declared": declared, "relative_change_to_1e4": rel, "tolerance": 5e-3,
            "pass": rel <= 5e-3, "seconds": time.perf_counter() - t0}


def three_grid_check():
    from core import hydraulics_hb_eccentric as ec

    r1, r2, tau0, k, n, q, ecc = 0.0635, 0.108, 7.18, 0.718, 0.2, 0.0063, 0.95
    t0 = time.perf_counter()
    e = ecc * (r2 - r1)
    shown = ec.eccentric_gradient(q, r1, r2, e, tau0, k, n)
    g_ref = 8.0 * (q / (math.pi * (r2 * r2 - r1 * r1))) / (2.0 * (r2 - r1))
    finest = ec.solve_flow(q, r1, r2, e, ec.papanastasiou(tau0, k, n, ec.M_REG / g_ref, 1e-9 * g_ref), (72, 216))
    finer = finest["g"] + (finest["g"] - shown["g_fine"]) / (1.5 ** 2 - 1.0)
    order = math.log(abs((shown["g_fine"] - shown["g_coarse"]) / (finest["g"] - shown["g_fine"]))) / math.log(1.5)
    rel = abs(shown["g"] / finer - 1)
    return {"g_shown": shown["g"], "g_three_grid": finer, "relative_difference": rel,
            "error_estimate": shown["error_estimate"], "observed_order": order,
            "pass": rel < shown["error_estimate"], "seconds": time.perf_counter() - t0}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json")
    args = parser.parse_args(argv)
    results = {name: run(case) for name, case in CASES.items()}
    for name, r in results.items():
        print(f"{'PASS' if r['pass'] else 'FAIL'}  {name:38s} rel {r['relative_error']:.2e} (tol {r['tolerance']:.0e})"
              f"  {r['seconds'] * 1000:.0f} ms")
    study = regularisation_study()
    print(f"{'PASS' if study['pass'] else 'FAIL'}  R1 regularisation M_REG 1e2/1e3/1e4: G = "
          + ", ".join(f"{v:.6g}" for v in study["g_pa_m"].values())
          + f" Pa/m; declared vs 1e4 {study['relative_change_to_1e4']:.2e} (tol 5e-03), {study['seconds']:.1f} s")
    grids = three_grid_check()
    print(f"{'PASS' if grids['pass'] else 'FAIL'}  G1 three-grid check (HB n 0.2, E 0.95): shown vs 3-grid "
          f"{grids['relative_difference']:.2e} < estimate {grids['error_estimate']:.2e}; observed order "
          f"{grids['observed_order']:.2f}, {grids['seconds']:.1f} s")
    passed = sum(r["pass"] for r in results.values()) + int(study["pass"]) + int(grids["pass"])
    total = len(results) + 2
    print(f"M627 HB eccentric annulus benchmark: {passed}/{total} passed")
    if args.json:
        Path(args.json).write_text(json.dumps({"cases": results, "regularisation": study, "three_grid": grids}, indent=2),
                                   encoding="utf-8")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
