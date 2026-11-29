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

TWS = ["tests/test_m603_witsml_transport_security.py"]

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
]


def main(argv=None) -> int:
    engine.MUTANTS = MUTANTS
    return engine.main(argv)


if __name__ == "__main__":
    sys.exit(main())
