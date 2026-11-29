#!/usr/bin/env python3
"""M692: cross-engine consistency of the laminar Herschel-Bulkley annulus engines on ONE shared SYNTHETIC case.

Engines: M416 slot (``core/hydraulics_hb_slot.py``), M538 exact concentric (``core/hydraulics_hb_annulus_exact.py``),
M627 eccentric (``core/hydraulics_hb_eccentric.py``), M617 open-ended surge (``core/surge_swab_open_end.py``).
Every relation checked here follows from the mathematics of the models themselves (limits and orderings); none is a
field or experimental validation, and none changes any engine.

Relations (each PASS / FAIL with the measured numbers):
* R-1  M627 at e = 0.01 (b - a) equals M538 (the concentric limit), relative difference < 3e-4;
* R-2  M627 laminar gradient decreases monotonically with eccentricity (e = 0.25, 0.5, 0.75 of the gap) and stays
       below M538 (eccentric laminar flow needs less pressure for the same rate - the direction the literature
       states; the M627 magnitude is NOT validated against data);
* R-3  M538 and M416 agree in the narrow laminar range (kappa = 0.9: |ratio - 1| < 1e-3);
* R-4  M617 annulus with a stationary wall reproduces M538's flow rate at the same gradient (rel < 1e-9);
* R-5  M617 open-ended gradient is below the closed-end gradient of the same geometry (flow split up the bore).

    python tools/quality/cross_engine_consistency_m692.py [--json OUT]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
CHECK_VERSION = "M692 cross-engine consistency v1"
# shared SYNTHETIC case (SI): 5 in pipe in an 8.5 in hole; HB 3.83 Pa, K 0.287 Pa.s^n, n 0.6
A, B, TAU0, K, N, Q = 0.0635, 0.108, 3.83, 0.287, 0.6, 0.02


def run() -> dict:
    from core import hydraulics_hb_annulus_exact as ex
    from core import hydraulics_hb_eccentric as ec
    from core import hydraulics_hb_slot as hb
    from core import surge_swab_open_end as oe

    checks = []
    exact = ex.solve_gradient(Q, B, A / B, TAU0, K, N)
    near = ec.eccentric_gradient(Q, A, B, 0.01 * (B - A), TAU0, K, N)["g"]
    rel = abs(near / exact - 1)
    checks.append({"id": "R-1", "relation": "M627 (e -> 0) equals M538", "m538_pa_m": exact, "m627_pa_m": near,
                   "rel_diff": rel, "tolerance": 3e-4, "pass": rel < 3e-4})
    series = [ec.eccentric_gradient(Q, A, B, f * (B - A), TAU0, K, N)["g"] for f in (0.25, 0.5, 0.75)]
    ok = series == sorted(series, reverse=True) and series[0] < exact
    checks.append({"id": "R-2", "relation": "M627 gradient falls with eccentricity, below M538",
                   "eccentricity_fraction": [0.25, 0.5, 0.75], "m627_pa_m": series,
                   "ratio_to_m538": [g / exact for g in series], "pass": ok})
    case = {"hole_id_in": 10.0, "pipe_od_in": 9.0, "length_ft": 1000.0, "flow_rate_gpm": 150.0, "density_ppg": 10.0,
            "tau0_lbf_100ft2": 8.0, "k_lbf_sn_100ft2": 0.5, "n_index": 0.6}
    e538 = ex.evaluate(case)
    e416 = hb.evaluate({**case, "roughness_in": 0.0, "transition_criterion": "founargiotakis-2008"})
    gap = abs(e538["gradient_psi_ft"] / e416["gradient_psi_ft"] - 1)
    checks.append({"id": "R-3", "relation": "M538 = M416 in the narrow laminar range (kappa 0.9)",
                   "m538_psi_ft": e538["gradient_psi_ft"], "m416_psi_ft": e416["gradient_psi_ft"],
                   "rel_diff": gap, "tolerance": 1e-3, "pass": gap < 1e-3 and e538["regime"] == ex.LAMINAR})
    q617 = oe.annulus_state(1500.0, 0.0, A, B, TAU0, K, N)["q"]
    q538 = ex.annulus_flow_rate(1500.0, B, A / B, TAU0, K, N)
    rel4 = abs(q617 / q538 - 1)
    checks.append({"id": "R-4", "relation": "M617 stationary-wall annulus = M538 flow at the same gradient",
                   "m617_m3_s": q617, "m538_m3_s": q538, "rel_diff": rel4, "tolerance": 1e-9, "pass": rel4 < 1e-9})
    closed = oe.solve_closed_end(0.5, A, B, TAU0, K, N)
    opened = oe.solve_open_end(0.5, A, B, 0.054, TAU0, K, N)["g"]
    checks.append({"id": "R-5", "relation": "M617 open-ended gradient < closed-ended gradient",
                   "closed_pa_m": closed, "open_pa_m": opened, "pass": opened < closed})
    return {"version": CHECK_VERSION, "case": {"a_m": A, "b_m": B, "tau0_pa": TAU0, "k_pa_sn": K, "n": N,
                                               "q_m3_s": Q},
            "checks": checks, "all_pass": all(c["pass"] for c in checks),
            "note": "Model-internal limits and orderings on SYNTHETIC inputs; not field or experimental validation."}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", default=None)
    args = parser.parse_args(argv)
    report = run()
    for c in report["checks"]:
        print(f"{c['id']} {'PASS' if c['pass'] else 'FAIL'}  {c['relation']}")
    print(f"{CHECK_VERSION}: {'ALL PASS' if report['all_pass'] else 'FAILURES'} - {report['note']}")
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0 if report["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
