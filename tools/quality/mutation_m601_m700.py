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
EC = "core/hydraulics_hb_eccentric.py"

TWS = ["tests/test_m603_witsml_transport_security.py"]
TWH = ["tests/test_m655_witsml_hardening.py"]
TOE = ["tests/test_m617_open_end_surge.py"]
TEC = ["tests/test_m627_hb_eccentric.py"]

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
    # ------------------------------------------------------------------ M655-M664 WITSML hardening
    Mutant("WS-prescan-off", WP, "    _prescan(raw, what)\n", "    pass\n", TWH,
           "the encoding-independent DOCTYPE / ENTITY / depth pass is skipped"),
    Mutant("WS-depth-unbounded", WP, "        if depth[0] > MAX_XML_DEPTH:\n", "        if False:\n", TWH,
           "element nesting is not bounded"),
    Mutant("WS-namespace-skipped", WP, "        if local in DATA_ELEMENTS and namespace != NS:\n",
           "        if False:\n", TWH, "a data element in a foreign namespace is skipped instead of refused"),
    Mutant("WS-integrity-off", WP, "            if row[\"md\"] < 0 or not 0.0 <= row[\"inc\"] <= 180.0:\n",
           "            if False:\n", TWH, "an impossible inclination reaches the preview"),
    Mutant("WS-replay-allowed", WP,
           "        if rev.get(\"source_type\") == \"witsml\" and "
           "str(rev.get(\"source_ref\") or \"\").endswith(marker):\n",
           "        if False:\n", TWH, "the same payload can be imported again"),
    Mutant("WS-ssrf-literals", WP, "    if literal is not None and not literal.is_loopback and (\n",
           "    if False and (\n", TWH, "link-local / unspecified / multicast IP literals are accepted"),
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
    # ------------------------------------------------------------------ M627-M636 HB eccentric annulus
    Mutant("EC-bipolar-focus", EC, "    f = (r2 * r2 - r1 * r1 + e * e) / (2.0 * e)\n",
           "    f = (r2 * r2 - r1 * r1 - e * e) / (2.0 * e)\n", TEC, "wrong bipolar focus position"),
    Mutant("EC-scale-factor-rhs", EC, "    unit_rhs = h[:, 1:-1] ** 2\n", "    unit_rhs = h[:, 1:-1]\n", TEC,
           "source term G h instead of G h^2 (conformal scale factor)"),
    Mutant("EC-half-domain-flow", EC, "    weight = 2.0 * dx * dy * h ** 2\n", "    weight = dx * dy * h ** 2\n", TEC,
           "the symmetric half of the annulus is not counted in Q"),
    Mutant("EC-shear-cross-term", EC,
           "    gam_x = np.sqrt(((u[:, 1:] - u[:, :-1]) / dx) ** 2 + "
           "(0.5 * (u_eta[:, 1:] + u_eta[:, :-1])) ** 2) / h_xf\n",
           "    gam_x = np.sqrt(((u[:, 1:] - u[:, :-1]) / dx) ** 2) / h_xf\n", TEC,
           "the circumferential velocity gradient is left out of the shear rate"),
    Mutant("EC-shear-unscaled", EC,
           "    gam_y = np.sqrt(((u[1:] - u[:-1]) / dy) ** 2 + (0.5 * (u_xi[1:] + u_xi[:-1])) ** 2) / h_yf\n",
           "    gam_y = np.sqrt(((u[1:] - u[:-1]) / dy) ** 2 + (0.5 * (u_xi[1:] + u_xi[:-1])) ** 2)\n", TEC,
           "shear rate not divided by the scale factor"),
    Mutant("EC-yield-halved", EC, "        return k * gamma ** (n - 1.0) + tau0 * (-np.expm1(-m * gamma)) / gamma\n",
           "        return k * gamma ** (n - 1.0) + 0.5 * tau0 * (-np.expm1(-m * gamma)) / gamma\n", TEC,
           "the yield-stress term is halved"),
    Mutant("EC-no-richardson", EC, "    g = fine[\"g\"] + (fine[\"g\"] - coarse[\"g\"]) / (ratio - 1.0)\n",
           "    g = fine[\"g\"]\n", TEC, "the fine-grid value is shown without extrapolation"),
    Mutant("EC-error-understated", EC, "\"error_estimate\": abs(fine[\"g\"] - g) / g,",
           "\"error_estimate\": abs(fine[\"g\"] - g) / g / 100.0,", TEC,
           "the numerical error estimate is understated"),
    Mutant("EC-error-gate-off", EC, "    if sol[\"error_estimate\"] > ERROR_LIMIT:\n", "    if False:\n", TEC,
           "values are shown whatever the numerical error estimate"),
    Mutant("EC-bingham-gate", EC, "    if bingham > BN_MAX:\n", "    if bingham > 10.0 * BN_MAX:\n", TEC,
           "plug-dominated flow beyond the qualified Bingham number is evaluated"),
    Mutant("EC-laminar-concentric-shear", EC, "    tau_w = g * dh / 4.0\n",
           "    tau_w = concentric[\"wall_shear_mean_lbf_100ft2\"] * PA_PER_HB_UNIT\n", TEC,
           "the laminar check uses the concentric wall shear instead of the eccentric gradient"),
    Mutant("EC-concentric-accepted", EC, "    if ecc == 0.0:\n", "    if ecc < 0.0:\n", TEC,
           "E = 0 is not sent to the exact concentric method"),
    Mutant("EC-nonconvergence-silent", EC,
           "    raise EccentricError(f\"the Picard iteration did not converge in {PICARD_ITER} steps\")\n",
           "    return {\"g\": g, \"iterations\": PICARD_ITER, \"u_max\": float(np.max(u))}\n", TEC,
           "an unconverged iteration is returned as a result"),
    Mutant("EC-loss-per-length", EC, "    loss = g * length / PA_PER_PSI\n", "    loss = g * M_PER_FT / PA_PER_PSI\n",
           TEC,
           "the loss is not multiplied by the declared length"),
    Mutant("EC-replay-unchecked", EC,
           "    if inputs_sha256(freeze(values)) != (inputs.get(\"inputs_sha256\") or {}).get(\"value\"):\n",
           "    if False:\n", TEC, "the replay skips the SHA-256 check"),
]


def main(argv=None) -> int:
    engine.MUTANTS = MUTANTS
    return engine.main(argv)


if __name__ == "__main__":
    sys.exit(main())
