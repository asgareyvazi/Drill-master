#!/usr/bin/env python3
"""M622: open-ended steady laminar surge / swab benchmark (SYNTHETIC). Expected values never come from the engine.

References computed here:
* N - Newtonian: closed form (log-profile annulus with a moving inner wall + Poiseuille bore with a moving wall,
  both linear in G), fixed frame, mass balance Q_bore + Q_an = pi (a^2 - c^2) v_p.
* C - Newtonian closed-end limit (Q_an = pi a^2 v_p) of the same closed form, for the internal check function.
* X - cross-engine: stationary-wall annulus vs ``core.hydraulics_hb_annulus_exact`` (M538).
* H - He et al. 2016 Tables 1-2 INPUT grid (four strings in a 6-in hole, r_h = 0.0762 m; the eight YPL fluids C1-C8;
  v_p = 0.25 and 2 m/s): the paper tabulates no outputs, so only invariants are checked (mass balance to 1e-9,
  open-end gradient below the closed-end gradient, gradient increasing with v_p). Not a validation.
Timings are measured on this machine and reported, not compared.

Usage::

    PYTHONPATH=. python tools/quality/benchmark_m617_open_end_surge.py [--json OUT]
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

# He et al. 2016 Table 1 (OD, ID in mm) and Table 2 YPL rows C1-C8 (tau0 Pa, K Pa s^n, n): inputs only
HE_PIPES = {"3.5-in DP": (88.9, 66.1), "4-in DP": (101.6, 88.3), "4-in casing": (114.3, 99.6),
            "4.75-in DC": (120.7, 44.5)}
HE_FLUIDS = {"C1": (9.00, 3.83, 0.41), "C2": (10.49, 0.97, 0.53), "C3": (11.01, 1.04, 0.52),
             "C4": (6.99, 1.71, 0.44), "C5": (6.22, 1.36, 0.43), "C6": (4.98, 0.34, 0.58),
             "C7": (4.98, 0.39, 0.52), "C8": (3.11, 0.74, 0.48)}
HE_RH = 0.0762


def _newtonian(vp, a, b, c, mu, closed=False):
    w = -vp

    def q_an(g):
        coef = (w - g / (4 * mu) * (b * b - a * a)) / math.log(a / b)
        poly = g / (4 * mu) * (b ** 4 / 4 - (b * b * a * a / 2 - a ** 4 / 4))
        logs = coef * (-b * b / 4 - (a * a / 2 * math.log(a / b) - a * a / 4))
        return 2 * math.pi * (poly + logs)

    def q_bore(g):
        return 0.0 if closed else math.pi * c * c * w + math.pi * g * c ** 4 / (8 * mu)

    target = math.pi * (a * a if closed else a * a - c * c) * vp
    total0 = q_an(0.0) + q_bore(0.0)
    return (target - total0) / (q_an(1.0) + q_bore(1.0) - total0)


CASES = {
    "N1 Newtonian 5 in DP / 8.5 in": ("N", 0.5, 0.0635, 0.108, 0.054, 0.05),
    "N2 Newtonian 3.5 in / 6 in": ("N", 1.2, 0.04445, 0.0762, 0.03305, 0.02),
    "N3 Newtonian thick wall": ("N", 0.25, 0.0603, 0.0762, 0.0222, 0.1),
    "N4 Newtonian 7 in / 12.5 in": ("N", 2.0, 0.0889, 0.1588, 0.0762, 0.01),
    "C1 Newtonian closed-end limit": ("C", 0.5, 0.0635, 0.108, 0.0, 0.05),
    "C2 Newtonian closed-end limit": ("C", 1.5, 0.0444, 0.0762, 0.0, 0.03),
    "X1 stationary wall vs M538 (HB)": ("X", 1500.0, 0.0635, 0.108, (5.0, 0.5, 0.6)),
    "X2 stationary wall vs M538 (PL)": ("X", 800.0, 0.0444, 0.0762, (0.0, 0.3, 0.4)),
    "X3 stationary wall vs M538 (BP)": ("X", 3000.0, 0.0889, 0.1588, (10.0, 0.05, 1.0)),
}


def run(case):
    from core import hydraulics_hb_annulus_exact as ex
    from core import surge_swab_open_end as oe

    kind = case[0]
    t0 = time.perf_counter()
    if kind == "N":
        _k, vp, a, b, c, mu = case
        got, expected, tol = oe.solve_open_end(vp, a, b, c, 0.0, mu, 1.0)["g"], _newtonian(vp, a, b, c, mu), 1e-10
    elif kind == "C":
        _k, vp, a, b, _c, mu = case
        got, expected, tol = oe.solve_closed_end(vp, a, b, 0.0, mu, 1.0), _newtonian(vp, a, b, 0.0, mu, True), 1e-10
    else:
        _k, g, a, b, (tau0, k, n) = case
        got = oe.annulus_state(g, 0.0, a, b, tau0, k, n)["q"]
        expected, tol = ex.annulus_flow_rate(g, b, a / b, tau0, k, n), 1e-10
    seconds = time.perf_counter() - t0
    rel = abs(got / expected - 1)
    return {"kind": kind, "expected": expected, "engine": got, "relative_error": rel, "tolerance": tol,
            "pass": rel <= tol, "seconds": seconds}


def he_grid():
    from core import surge_swab_open_end as oe

    rows, t0 = [], time.perf_counter()
    for pipe, (od, idm) in HE_PIPES.items():
        a, c = od / 2000.0, idm / 2000.0
        for fluid, (tau0, k, n) in HE_FLUIDS.items():
            slow, fast = (oe.solve_open_end(vp, a, HE_RH, c, tau0, k, n) for vp in (0.25, 2.0))
            closed = oe.solve_closed_end(0.25, a, HE_RH, tau0, k, n)
            residual = max(abs(s["q_bore"] + s["q_annulus"] - s["displaced"]) / s["displaced"] for s in (slow, fast))
            ok = residual <= 1e-9 and slow["g"] <= closed * (1 + 1e-12) and fast["g"] > slow["g"]
            rows.append({"pipe": pipe, "fluid": fluid, "g_pa_m_vp_0.25": slow["g"], "g_pa_m_vp_2": fast["g"],
                         "g_closed_vp_0.25": closed, "mass_residual": residual, "pass": ok})
    return {"rows": rows, "pass": all(r["pass"] for r in rows), "seconds": time.perf_counter() - t0}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json")
    args = parser.parse_args(argv)
    results = {name: run(case) for name, case in CASES.items()}
    for name, r in results.items():
        print(f"{'PASS' if r['pass'] else 'FAIL'}  {name:34s} rel {r['relative_error']:.2e} (tol {r['tolerance']:.0e})"
              f"  {r['seconds'] * 1000:.0f} ms")
    grid = he_grid()
    locked = sum(1 for r in grid["rows"] if r["g_pa_m_vp_0.25"] >= r["g_closed_vp_0.25"] * (1 - 1e-9))
    print(f"{'PASS' if grid['pass'] else 'FAIL'}  H  He 2016 input grid invariants: {len(grid['rows'])} cases, "
          f"{locked} with the bore locked by the yield stress (= closed-end), {grid['seconds']:.1f} s")
    passed = sum(r["pass"] for r in results.values()) + int(grid["pass"])
    total = len(results) + 1
    print(f"M617 open-ended surge benchmark: {passed}/{total} passed")
    if args.json:
        Path(args.json).write_text(json.dumps({"cases": results, "he_grid": grid}, indent=2), encoding="utf-8")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
