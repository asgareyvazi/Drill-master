#!/usr/bin/env python3
"""M649: internal-consistency audit of the Erge 2015 transition correlations AS TRANSCRIBED in M416 (e = 0).

This is not a verification against the primary paper, which has not been read. It checks the transcribed
formulas on the declared domain (0.1 < n' < 1, 0.3 <= kappa <= 0.99):
* the formulas are retyped here and must equal ``core.hydraulics_hb_slot.transition_band``;
* Re2 > Re1 inside the fitted Re2 range 0.15 < n' < 0.4 (band ordering);
* where the band inverts (Re2 <= Re1) outside that range, which is why M416 must refuse Re_G >= Re1 there;
* Re1 is monotone in n', and the kappa factor stays positive.
M416 numbers are never changed by this tool.

Usage::

    PYTHONPATH=. python tools/quality/erge_correlation_audit_m649.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def retyped(n_prime: float, kappa: float):
    re1 = 2100.0 * n_prime ** 0.331 * (1.0 + 1.402 * kappa - 0.977 * kappa ** 2)
    return re1, 2900.0 * n_prime ** (-0.039 * re1 ** 0.307)


def audit(points: int = 300):
    from core import hydraulics_hb_slot as hb

    ns = [0.1 + (0.999 - 0.1) * i / (points - 1) for i in range(points)]
    ks = [0.3 + (0.99 - 0.3) * j / (points - 1) for j in range(points)]
    worst_retype, inverted, inverted_fitted, ratios = 0.0, [], 0, []
    for n in ns:
        for k in ks:
            got, want = hb.transition_band("erge-2015", n, k), retyped(n, k)
            worst_retype = max(worst_retype, abs(got[0] / want[0] - 1), abs(got[1] / want[1] - 1))
            if got[1] <= got[0]:
                inverted.append(n)
                if hb.ERGE_RE2_N_RANGE[0] < n < hb.ERGE_RE2_N_RANGE[1]:
                    inverted_fitted += 1
            elif hb.ERGE_RE2_N_RANGE[0] < n < hb.ERGE_RE2_N_RANGE[1]:
                ratios.append(got[1] / got[0])
    re1_line = [retyped(n, 0.5)[0] for n in ns]
    kappa_factor_min = min(1.0 + 1.402 * k - 0.977 * k * k for k in ks)
    return {"grid": points * points, "max_retype_difference": worst_retype, "inverted_cells": len(inverted),
            "inverted_inside_fitted_range": inverted_fitted, "lowest_inverted_n": min(inverted) if inverted else None,
            "re2_over_re1_fitted": (min(ratios), max(ratios)),
            "re1_monotone_in_n": all(b > a for a, b in zip(re1_line, re1_line[1:])),
            "kappa_factor_min": kappa_factor_min, "newtonian_band_kappa_0_5": retyped(1.0, 0.5)}


def main() -> int:
    r = audit()
    lo, hi = r["re2_over_re1_fitted"]
    print(f"grid {r['grid']} points (0.1 < n' < 1, 0.3 <= kappa <= 0.99)")
    print(f"retyped vs M416 transition_band: max relative difference {r['max_retype_difference']:.1e}")
    print(f"inside the fitted Re2 range 0.15 < n' < 0.4: Re2/Re1 in [{lo:.3f}, {hi:.3f}], "
          f"inverted cells {r['inverted_inside_fitted_range']}")
    print(f"outside it: {r['inverted_cells']} inverted cells (Re2 <= Re1), lowest n' {r['lowest_inverted_n']:.4f}; "
          "M416 refuses Re_G >= Re1 there (necessary, not only conservative)")
    print(f"Re1 monotone in n': {r['re1_monotone_in_n']}; kappa factor min {r['kappa_factor_min']:.4f} (> 0)")
    re1, re2 = r["newtonian_band_kappa_0_5"]
    print(f"n' = 1, kappa = 0.5: Re1 {re1:.1f}, Re2 {re2:.1f} (inverted; outside the fitted range)")
    ok = (r["max_retype_difference"] < 1e-12 and r["inverted_inside_fitted_range"] == 0 and r["re1_monotone_in_n"]
          and r["kappa_factor_min"] > 0)
    print("M649 Erge transcription audit:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
