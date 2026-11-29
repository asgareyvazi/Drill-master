#!/usr/bin/env python3
"""Repeatable mutation run for M601-M700 (forensic corrections, WITSML hardening and the later missions).

Same engine and rules as ``tools/quality/mutation_m521_m600.py`` (``tools/quality/mutation_m46.py``): one realistic
defect per mutant in a scratch copy, the listed tests must KILL it, an anchor that does not match exactly once is
INVALID, ``--only`` never gives complete=True. Mutation results show which defects the tests detect; they are not a
proof of correctness.

Usage::

    python tools/quality/mutation_m601_m700.py [--json OUT] [--only ID[,ID...]]
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import mutation_m46 as engine  # noqa: E402
from mutation_m46 import Mutant  # noqa: E402

WP = "core/witsml_pilot.py"

OE = "core/surge_swab_open_end.py"

TWS = ["tests/test_m603_witsml_transport_security.py"]
TOE = ["tests/test_m617_open_end_surge.py"]

MUTANTS = [
    # ------------------------------------------------------------------ M603 / M656-M657 WITSML transport
    Mutant("WS-redirect-followed", WP,
           "            return None        # urllib then raises HTTPError(3xx); http_transport reports it as a refused redirect\n",
           "            return super().redirect_request(req, fp, code, msg, headers, newurl)\n", TWS,
           "a 301/302/303 is followed and the Basic credentials are sent to the redirect target"),
    Mutant("WS-redirect-retried", WP,
           "                                             \"store URL\") from None\n",
           "                                             \"store URL\", retryable=True) from None\n", TWS,
           "a refused redirect is retried"),
    Mutant("WS-default-opener", WP, "            with opener.open(req, timeout=float(spec.timeout_s)) as resp:",
           "            with urllib.request.urlopen(req, timeout=float(spec.timeout_s)) as resp:", TWS,
           "the default urllib opener (redirect follower) is used again"),
    Mutant("WS-tls-unverified", WP, "    context = ssl.create_default_context()\n",
           "    context = ssl._create_unverified_context()\n    context.verify_mode = ssl.CERT_REQUIRED\n"
           "    context.check_hostname = True\n    context = ssl._create_unverified_context()\n", TWS,
           "certificate verification is switched off"),
    # ------------------------------------------------------------------ M617-M626 open-ended surge / swab
    Mutant("OE-closed-end-balance", OE, "    displaced = math.pi * (a * a - c * c) * vp\n",
           "    displaced = math.pi * a * a * vp\n", TOE, "the open-ended balance uses the closed-end displacement"),
    Mutant("OE-bore-wall-sign", OE,
           "        return (bore_flow_rate(g, -vp, c, tau0, k, n) + annulus_state(g, -vp, a, b, tau0, k, n)[\"q\"]) - "
           "displaced\n",
           "        return (bore_flow_rate(g, vp, c, tau0, k, n) + annulus_state(g, -vp, a, b, tau0, k, n)[\"q\"]) - "
           "displaced\n", TOE, "the bore wall moves the wrong way"),
    Mutant("OE-by-parts-sign", OE, "    q = -math.pi * a * a * wall_velocity - math.pi * _integral(",
           "    q = -math.pi * a * a * wall_velocity + math.pi * _integral(", TOE,
           "sign error in the integration-by-parts flow rate"),
    Mutant("OE-plug-radius", OE, "    r1 = 2.0 * tau0 / g\n", "    r1 = tau0 / g\n", TOE,
           "bore plug radius tau0 / G instead of 2 tau0 / G"),
    Mutant("OE-yield-ignored", OE,
           "        return np.sign(tau) * np.power(np.maximum(np.abs(tau) - tau0, 0.0) / k, 1.0 / n)\n",
           "        return np.sign(tau) * np.power(np.abs(tau) / k, 1.0 / n)\n", TOE,
           "the annular yield stress is ignored"),
    Mutant("OE-no-breakpoints", OE, "    return [a, *sorted(cuts), b]\n", "    return [a, b]\n", TOE,
           "quadrature not split at the plug edges and the zero-stress radius"),
    Mutant("OE-bore-exponent", OE, "np.power(np.maximum(0.5 * g * r - tau0, 0.0) / k, 1.0 / n)",
           "np.power(np.maximum(0.5 * g * r - tau0, 0.0) / k, n)", TOE, "bore shear rate exponent n instead of 1/n"),
    Mutant("OE-clinging-factor", OE, "    return (1.0 - kd * kd + 2.0 * kd * kd * ln) / (2.0 * (kd * kd - 1.0) * ln)\n",
           "    return (1.0 - kd * kd + 2.0 * kd * kd * ln) / ((kd * kd - 1.0) * ln)\n", TOE,
           "clinging factor missing the factor 2"),
    Mutant("OE-gate-annulus-only", OE, "    if max(re_an, re_pi) >= limit:\n", "    if re_an >= limit:\n", TOE,
           "the laminar gate ignores the bore Reynolds number"),
    Mutant("OE-kd-gate", OE, "    if kd <= KD_MIN:\n", "    if kd < 0.0:\n", TOE,
           "the K_d > 0.3 validity of the source's Reynolds number is not enforced"),
    Mutant("OE-swab-sign", OE, "              \"swab_pressure_psi\": -dp_psi,\n",
           "              \"swab_pressure_psi\": dp_psi,\n", TOE, "swab reported with the surge sign"),
    Mutant("OE-swab-emw", OE, "        result[\"swab_emw_ppg\"] = v[\"density_ppg\"] - delta_ppg\n",
           "        result[\"swab_emw_ppg\"] = v[\"density_ppg\"] + delta_ppg\n", TOE, "swab EMW above the mud weight"),
    Mutant("OE-replay-unchecked", OE,
           "    if inputs_sha256(freeze(values)) != (inputs.get(\"inputs_sha256\") or {}).get(\"value\"):\n",
           "    if False:\n", TOE, "the replay skips the SHA-256 check"),
    Mutant("OE-closed-string-accepted", OE, "    if dpi == 0:\n", "    if dpi < 0:\n", TOE,
           "a solid (closed) string is evaluated as open-ended"),
]


def main(argv=None) -> int:
    engine.MUTANTS = MUTANTS
    return engine.main(argv)


if __name__ == "__main__":
    sys.exit(main())
