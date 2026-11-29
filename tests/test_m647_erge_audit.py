"""M647-M654: Erge bibliography verification and transcription audit. M416 numbers stay unchanged, Erge stays NOT
VERIFIED, and the refusal outside the fitted Re2 range is guarded at both ends (the band inverts at high n')."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from core import hydraulics_hb_slot as hb

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "engineering" / "sources" / "M647_M654_ERGE_BIBLIOGRAPHY_AND_CORRELATION_AUDIT.md"
sys.path.insert(0, str(ROOT / "tools" / "quality"))

import erge_correlation_audit_m649 as audit  # noqa: E402


def test_transcription_audit_passes_and_finds_the_inverted_band():
    r = audit.audit(points=120)
    assert r["max_retype_difference"] == 0.0 and r["inverted_inside_fitted_range"] == 0
    assert r["inverted_cells"] > 0 and 0.85 < r["lowest_inverted_n"] < 0.95
    re1, re2 = audit.retyped(1.0, 0.5)
    assert re2 < re1 and hb.transition_band("erge-2015", 1.0, 0.5) == (re1, re2)


def _case(**over):
    base = {"hole_id_in": 8.5, "pipe_od_in": 5.0, "length_ft": 1000.0, "flow_rate_gpm": 300.0, "density_ppg": 10.0,
            "tau0_lbf_100ft2": 0.0, "k_lbf_sn_100ft2": 0.01, "n_index": 1.0, "roughness_in": 0.0018,
            "transition_criterion": "erge-2015"}
    base.update(over)
    return hb.evaluate(base)


def test_m416_refuses_the_inverted_band_at_high_n_prime():
    """Power law n = 0.95 (n' = n): Re1 > Re2 here, so any flow at or above Re1 must be refused."""
    re1, re2 = hb.transition_band("erge-2015", 0.95, 5.0 / 8.5)
    assert re2 < re1
    r = _case(n_index=0.95, flow_rate_gpm=1200.0)
    assert r["status"] == hb.NOT_ASSESSED and "fitted only" in r["reason"] and "n' = 0.9500" in r["reason"]
    laminar = _case(n_index=0.95, flow_rate_gpm=20.0)
    assert laminar["status"] == hb.COMPUTED and laminar["regime"] == hb.LAMINAR


def test_erge_stays_not_verified_and_m416_version_unchanged():
    assert "NOT VERIFIED" in hb.UNVERIFIED_CRITERIA["erge-2015"]
    assert hb.ERGE_RE2_N_RANGE == (0.15, 0.4)
    assert hb.transition_band("erge-2015", 0.3, 0.5) == pytest.approx(audit.retyped(0.3, 0.5), rel=0)


def test_bibliography_record_is_explicit():
    text = DOC.read_text(encoding="utf-8")
    for needle in ("10.2118/167950-PA", "10.2118/167950-MS", "10.1016/j.petrol.2015.02.007",
                   "10.1016/j.jngse.2015.07.030", "10.1115/1.4027565", "Laminar to turbulent transition of yield power law fluids in annuli",
                   "supported at abstract level", "NOT VERIFIED", "No coefficient correction is proposed"):
        assert needle in text, needle
