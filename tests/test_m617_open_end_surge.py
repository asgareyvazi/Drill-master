"""M617-M626: open-ended steady laminar surge / swab (method m617.surge_swab_open_end).

Expected values are independent of the engine:
* a Newtonian closed form written out here (log-profile annulus with a moving inner wall + Poiseuille bore with a
  moving wall, both linear in G, solved directly);
* the power-law and Buckingham-Reiner pipe formulas;
* a brute-force HB solver in this file (dense trapezoid, the flow rate from the velocity profile itself, not by parts);
* the stationary-wall annulus of M538 (cross-engine consistency);
* the Newtonian Couette mean velocity for He et al. 2016's clinging factor.
SYNTHETIC inputs only. Linux offscreen Qt is not desktop acceptance. No open-ended measurement exists in this sandbox.
"""
from __future__ import annotations

import inspect
import math
import os

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from core import calculation_history as ch  # noqa: E402
from core import history_replay as hr  # noqa: E402
from core import hydraulics_hb_annulus_exact as ex  # noqa: E402
from core import method_catalogue as mc  # noqa: E402
from core import surge_swab as m420  # noqa: E402
from core import surge_swab_open_end as oe  # noqa: E402
from tests.test_m73_contracts_history import db  # noqa: E402,F401

BASE = {"trip_speed_ft_min": 90.0, "hole_id_in": 8.5, "pipe_od_in": 5.0, "pipe_id_in": 4.276, "length_ft": 1000.0,
        "density_ppg": 10.0, "tau0_lbf_100ft2": 8.0, "k_lbf_sn_100ft2": 0.6, "n_index": 0.6,
        "laminar_re_limit": 2100.0}


# ---- independent references ------------------------------------------------------------------------------------------
def newtonian_open_end(vp, a, b, c, mu):
    w = -vp

    def q_an(g):
        coef = (w - g / (4 * mu) * (b * b - a * a)) / math.log(a / b)
        poly = g / (4 * mu) * ((b ** 4 / 2 - b ** 4 / 4) - (b * b * a * a / 2 - a ** 4 / 4))
        logs = coef * ((-b * b / 4) - (a * a / 2 * math.log(a / b) - a * a / 4))
        return 2 * math.pi * (poly + logs)

    def q_bore(g):
        return math.pi * c * c * w + math.pi * g * c ** 4 / (8 * mu)

    total0 = q_an(0.0) + q_bore(0.0)
    slope = q_an(1.0) + q_bore(1.0) - total0
    g = (math.pi * (a * a - c * c) * vp - total0) / slope
    return g, q_an(g), q_bore(g)


def newtonian_closed_end(vp, a, b, mu):
    w = -vp

    def q_an(g):
        coef = (w - g / (4 * mu) * (b * b - a * a)) / math.log(a / b)
        poly = g / (4 * mu) * ((b ** 4 / 4) - (b * b * a * a / 2 - a ** 4 / 4))
        logs = coef * ((-b * b / 4) - (a * a / 2 * math.log(a / b) - a * a / 4))
        return 2 * math.pi * (poly + logs)

    return (math.pi * a * a * vp - q_an(0.0)) / (q_an(1.0) - q_an(0.0))


def brute_open_end(vp, a, b, c, tau0, k, n, points=6_001):
    """Independent HB solver: dense trapezoid, Q from the velocity profile, plain bisection everywhere."""
    r = np.linspace(a, b, points)
    rb = np.linspace(0.0, c, points)

    def rate(tau):
        return np.sign(tau) * np.maximum(np.abs(tau) - tau0, 0.0) ** (1.0 / n) / k ** (1.0 / n)

    def annulus_q(g):
        def profile(cc):
            gam = rate(cc / r - 0.5 * g * r)
            return -vp + np.concatenate(([0.0], np.cumsum(0.5 * (gam[1:] + gam[:-1]) * np.diff(r))))

        lo, hi = -1.0, 1.0
        while profile(lo)[-1] > 0:
            lo *= 2
        while profile(hi)[-1] < 0:
            hi *= 2
        for _ in range(70):
            mid = 0.5 * (lo + hi)
            if profile(mid)[-1] < 0:
                lo = mid
            else:
                hi = mid
        u = profile(0.5 * (lo + hi))
        return np.trapezoid(2 * np.pi * r * u, r)

    def bore_q(g):
        gam = rate(-0.5 * g * rb)
        tail = np.concatenate(([0.0], np.cumsum(0.5 * (gam[1:] + gam[:-1]) * np.diff(rb))))
        u = -vp - (tail[-1] - tail)                                         # u(c) = -vp, integrate inward
        return np.trapezoid(2 * np.pi * rb * u, rb)

    target = math.pi * (a * a - c * c) * vp
    lo, hi = 0.0, 1.0
    while annulus_q(hi) + bore_q(hi) < target:
        hi *= 2
    for _ in range(40):
        mid = 0.5 * (lo + hi)
        if annulus_q(mid) + bore_q(mid) < target:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


# ---- physics ---------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("vp,a,b,c,mu", [(0.5, 0.0635, 0.108, 0.054, 0.05), (1.2, 0.0444, 0.0762, 0.0331, 0.02),
                                         (0.25, 0.0603, 0.0762, 0.0222, 0.1), (2.0, 0.0889, 0.1588, 0.0762, 0.01)])
def test_newtonian_matches_independent_closed_form(vp, a, b, c, mu):
    sol = oe.solve_open_end(vp, a, b, c, 0.0, mu, 1.0)
    g, q_an, q_bore = newtonian_open_end(vp, a, b, c, mu)
    assert sol["g"] == pytest.approx(g, rel=1e-10)
    assert sol["q_annulus"] == pytest.approx(q_an, rel=1e-9, abs=1e-15)
    assert sol["q_bore"] == pytest.approx(q_bore, rel=1e-9, abs=1e-15)
    assert oe.solve_closed_end(vp, a, b, 0.0, mu, 1.0) == pytest.approx(newtonian_closed_end(vp, a, b, mu), rel=1e-10)


def test_bore_matches_power_law_and_buckingham_reiner():
    g, radius = 2000.0, 0.05
    k, n = 0.8, 0.5
    expected = math.pi * n / (3 * n + 1) * (g / (2 * k)) ** (1 / n) * radius ** (3 + 1 / n)
    assert oe.bore_flow_rate(g, 0.0, radius, 0.0, k, n) == pytest.approx(expected, rel=1e-12)
    tau0, mu = 5.0, 0.03
    x = 2 * tau0 / g / radius
    expected = math.pi * radius ** 4 * g / (8 * mu) * (1 - 4 / 3 * x + x ** 4 / 3)
    assert oe.bore_flow_rate(g, 0.0, radius, tau0, mu, 1.0) == pytest.approx(expected, rel=1e-12)
    assert oe.bore_flow_rate(g, -0.3, radius, 60.0, mu, 1.0) == pytest.approx(-0.3 * math.pi * radius ** 2)


@pytest.mark.parametrize("tau0,k,n", [(5.0, 0.5, 0.6), (0.0, 0.3, 0.4), (10.0, 0.05, 1.0), (3.0, 1.2, 0.25)])
def test_stationary_wall_annulus_equals_m538(tau0, k, n):
    q = oe.annulus_state(1500.0, 0.0, 0.0635, 0.108, tau0, k, n)["q"]
    assert q == pytest.approx(ex.annulus_flow_rate(1500.0, 0.108, 0.0635 / 0.108, tau0, k, n), rel=1e-10)


@pytest.mark.parametrize("tau0,k,n,vp", [(4.0, 0.6, 0.55, 0.5), (12.0, 0.3, 0.7, 0.25), (0.0, 0.9, 0.45, 1.0)])
def test_hb_open_end_matches_brute_force_solver(tau0, k, n, vp):
    a, b, c = 0.0635, 0.108, 0.054
    sol = oe.solve_open_end(vp, a, b, c, tau0, k, n)
    assert sol["g"] == pytest.approx(brute_open_end(vp, a, b, c, tau0, k, n), rel=2e-4)
    assert (sol["q_bore"] + sol["q_annulus"]) == pytest.approx(sol["displaced"], rel=1e-10)


def test_open_end_lies_below_closed_end_and_tends_to_it_as_the_bore_closes():
    a, b, tau0, k, n, vp = 0.0635, 0.108, 7.0, 0.6, 0.55, 0.5
    closed = oe.solve_closed_end(vp, a, b, tau0, k, n)
    gradients = [oe.solve_open_end(vp, a, b, c, tau0, k, n)["g"] for c in (0.054, 0.045, 0.035)]
    assert gradients == sorted(gradients) and len(set(gradients)) == 3   # a smaller bore pushes more fluid up the annulus
    assert gradients[-1] < closed * (1 - 1e-3)
    plug_radius = 2 * tau0 / closed                      # yield stress locks any bore narrower than 2 tau0 / G
    for c in (0.95 * plug_radius, 0.005):
        assert oe.solve_open_end(vp, a, b, c, tau0, k, n)["g"] == pytest.approx(closed, rel=1e-9)
    newtonian_closed = oe.solve_closed_end(vp, a, b, 0.0, k, 1.0)
    assert oe.solve_open_end(vp, a, b, 0.0005, 0.0, k, 1.0)["g"] == pytest.approx(newtonian_closed, rel=1e-3)


def test_gradient_increases_with_pipe_speed_and_is_zero_at_rest():
    gs = [oe.solve_open_end(vp, 0.0635, 0.108, 0.054, 7.0, 0.6, 0.55)["g"] for vp in (0.0, 0.1, 0.5, 1.0, 2.0)]
    assert gs[0] == 0.0 and gs == sorted(gs) and len(set(gs)) == len(gs)


def test_clinging_factor_is_the_newtonian_couette_mean():
    for kd in (0.31, 0.5, 0.79, 0.95):
        couette = 2 * ((-0.25) - (kd * kd / 2 * math.log(kd) - kd * kd / 4)) / math.log(kd) / (1 - kd * kd)
        assert oe.clinging_factor(kd) == pytest.approx(couette, rel=1e-12)


def test_reynolds_reduces_to_newtonian_pipe_reynolds():
    rho, v, d, mu = 1000.0, 1.3, 0.1, 0.01
    assert oe.generalised_reynolds(rho, v, d, 0.0, mu, 1.0, 0.25, 0.75) == pytest.approx(rho * v * d / mu, rel=1e-12)
    assert oe.generalised_reynolds(rho, 0.0, d, 0.0, mu, 1.0, 0.25, 0.75) == 0.0


# ---- evaluate: units, gates, missing stays missing ---------------------------------------------------------------
def test_evaluate_reports_split_emw_and_symmetric_swab():
    result = oe.evaluate({**BASE, "tvd_ft": 9000.0})
    assert result["status"] == oe.COMPUTED
    assert result["swab_pressure_psi"] == -result["surge_pressure_psi"] > -1e9
    assert result["surge_pressure_psi"] == pytest.approx(result["surge_gradient_psi_ft"] * 1000.0, rel=1e-12)
    delta = result["surge_pressure_psi"] / (0.051948 * 9000.0)
    assert result["surge_emw_ppg"] == pytest.approx(10.0 + delta, rel=1e-4)
    assert result["swab_emw_ppg"] == pytest.approx(10.0 - delta, rel=1e-4)
    displaced = 90.0 / 60.0 * math.pi / 4 * (5.0 ** 2 - 4.276 ** 2) * 0.0254 ** 2 * 0.3048 * 60.0 / 3.785411784e-3
    assert result["displaced_rate_gpm"] == pytest.approx(displaced, rel=1e-12)
    assert abs(result["mass_balance_residual_gpm"]) < 1e-9
    assert "surge_emw_ppg" not in oe.evaluate(BASE)
    assert "EMW: NOT ENTERED" in "\n".join(oe.summary_lines(oe.evaluate(BASE)))


def test_si_conversion_matches_the_engine_directly():
    result = oe.evaluate(BASE)
    sol = oe.solve_open_end(90.0 * 0.3048 / 60, 2.5 * 0.0254, 4.25 * 0.0254, 2.138 * 0.0254,
                            8.0 * ex.PA_PER_HB_UNIT, 0.6 * ex.PA_PER_HB_UNIT, 0.6)
    assert result["surge_gradient_psi_ft"] == pytest.approx(sol["g"] * 0.3048 / ex.PA_PER_PSI, rel=1e-12)


@pytest.mark.parametrize("change,needle", [
    ({"density_ppg": None}, "missing: density_ppg"), ({"laminar_re_limit": None}, "missing: laminar_re_limit"),
    ({"pipe_id_in": 0.0}, "m420.surge_swab"), ({"n_index": 1.3}, "flow index"), ({"hole_id_in": 17.5}, "<= 0.3"),
    ({"laminar_re_limit": 1.0}, "laminar only"),
])
def test_not_assessed_cases(change, needle):
    result = oe.evaluate({**BASE, **change})
    assert result["status"] == oe.NOT_ASSESSED and needle in result["reason"]
    assert "surge_pressure_psi" not in result
    assert oe.summary_lines(result)[0].startswith("NOT ASSESSED")


@pytest.mark.parametrize("change", [{"pipe_od_in": 9.0}, {"pipe_id_in": 5.0}, {"pipe_id_in": -1.0},
                                    {"trip_speed_ft_min": -5.0}, {"length_ft": 0.0}, {"tvd_ft": -1.0},
                                    {"density_ppg": "abc"}, {"k_lbf_sn_100ft2": float("nan")}, {"n_index": True},
                                    {"unknown": 1.0}])
def test_invalid_inputs_are_refused(change):
    with pytest.raises(oe.OpenEndSurgeError):
        oe.evaluate({**BASE, **change})


def test_laminar_gate_uses_both_paths():
    computed = oe.evaluate(BASE)
    low, high = sorted((computed["re_annulus"], computed["re_bore"]))
    assert low < high
    gated = oe.evaluate({**BASE, "laminar_re_limit": 0.5 * (low + high)})
    assert gated["status"] == oe.NOT_ASSESSED and "laminar only" in gated["reason"]
    assert oe.evaluate({**BASE, "laminar_re_limit": high * 1.0001})["status"] == oe.COMPUTED


def test_zero_speed_is_a_value_not_missing():
    result = oe.evaluate({**BASE, "trip_speed_ft_min": 0.0})
    assert result["status"] == oe.COMPUTED and result["surge_pressure_psi"] == 0.0


def test_yield_stress_large_enough_to_lock_the_bore_still_balances():
    sol = oe.solve_open_end(0.3, 0.0635, 0.108, 0.02, 400.0, 0.5, 0.6)
    assert (sol["q_bore"] + sol["q_annulus"]) == pytest.approx(sol["displaced"], rel=1e-9)
    assert sol["g"] > 0


# ---- contract, catalogue, persistence, replay, M420 untouched --------------------------------------------------------
def test_contract_catalogue_units_and_m420_unchanged():
    assert oe.METHOD_ID == "m617.surge_swab_open_end" and oe.METHOD_ID in hr.SERVICE_MODULES
    entry = next(e for e in mc.catalogue() if e.method_id == oe.METHOD_ID)
    assert entry.version == oe.METHOD_VERSION and entry.approval == mc.NOT_APPROVED and mc.OWNER_APPROVALS == {}
    assert "analytical limits only" in entry.limits and "M420 unchanged" in entry.limits
    for key, unit in oe.RESULT_FIELDS:
        assert hr._unit_of(oe.METHOD_ID, key) == unit and unit in hr.FIELD_TOLERANCES
    assert "SCREENING" in oe.LABEL and "NOT against open-ended measurements" in oe.LABEL
    assert "APPROVED" not in oe.LABEL and "COMPLETE" not in oe.LABEL.upper()
    assert m420.METHOD_ID == "m420.surge_swab" and "closed-end string v1" in m420.METHOD_VERSION
    closed = m420.evaluate({"trip_speed_ft_min": 90, "clinging_constant": 0.45, "density_ppg": 10, "tau0_lbf_100ft2": 8,
                            "k_lbf_sn_100ft2": 0.6, "n_index": 0.6, "roughness_in": 0.0006,
                            "transition_criterion": "founargiotakis-2008", "pipe_end": "open"},
                           [{"hole_id_in": 8.5, "pipe_od_in": 5.0, "length_ft": 1000}])
    assert closed["status"] == m420.NOT_ASSESSED and "NOT IMPLEMENTED" in closed["reason"]


def test_hash_snapshot_is_deterministic_and_input_sensitive():
    first, second = oe.evaluate(BASE), oe.evaluate(dict(reversed(list(BASE.items()))))
    assert first["inputs_sha256"] == second["inputs_sha256"]
    assert first["surge_pressure_psi"] == second["surge_pressure_psi"]
    assert oe.evaluate({**BASE, "pipe_id_in": 4.0})["inputs_sha256"] != first["inputs_sha256"]


def test_save_and_replay_match_and_tamper_is_refused(db):  # noqa: F811
    result = oe.evaluate({**BASE, "tvd_ft": 9000.0})
    case = oe.save_case(db, result, well_id=db.test_well_id)
    entry = next(e for e in ch.load_history(db, sources=["Calculation case"]) if e.record_id == case["id"])
    assert ch.recalculate_entry(entry, db)["status"] == "MATCH"
    inputs, _results = oe.case_payload(result)
    inputs["pipe_id_in"]["value"] = 4.0
    with pytest.raises(oe.IntegrityError):
        oe.replay_results(inputs)
    with pytest.raises(ValueError):
        oe.save_case(db, oe.evaluate({**BASE, "density_ppg": None}), well_id=db.test_well_id)


def test_w13_open_end_dialog_runs_saves_and_replays(db):  # noqa: F811
    from PySide6 import QtWidgets
    from PySide6.QtCore import QCoreApplication, QEvent

    from tabs.w13_Engineering_Calculator import EngineeringCalculatorTab

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    tab = EngineeringCalculatorTab(db)
    dialog = None
    try:
        tab.on_well_changed(db.test_well_id, {"name": "SYN-C-01"})
        buttons = [b.text() for b in tab.findChildren(QtWidgets.QPushButton)]
        assert "📉 Surge/Swab HB (open-end)" in buttons and "📉 Surge/Swab HB (closed-end)" in buttons
        dialog = tab.hy_surge_open_dialog()
        assert dialog.findChild(QtWidgets.QLabel, "m617_banner") is not None
        assert all(not edit.text() for edit in dialog.edits.values())                  # nothing is defaulted
        first = dialog.run()
        assert first["status"] == oe.NOT_ASSESSED and not dialog.save_btn.isEnabled()
        for key, value in BASE.items():
            dialog.set_value(key, value)
        result = dialog.run()
        assert result["status"] == oe.COMPUTED and "Surge +" in dialog.summary.text()
        assert dialog.save_btn.isEnabled()
        case = dialog.save()
        entry = next(e for e in ch.load_history(db, sources=["Calculation case"]) if e.record_id == case["id"])
        assert ch.recalculate_entry(entry, db)["status"] == "MATCH"
        dialog.set_value("pipe_od_in", 9.0)
        assert dialog.run() is None and "Not run" in dialog.summary.text()
    finally:
        if dialog is not None:
            dialog.deleteLater()
        tab.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()


def test_w13_handler_holds_no_formula():
    from tabs.w13_Engineering_Calculator import EngineeringCalculatorTab

    src = inspect.getsource(EngineeringCalculatorTab.hy_surge_open_dialog)
    assert 'well_id=getattr(self, "current_well_id", None)' in src
    assert "math." not in src and "**" not in src
