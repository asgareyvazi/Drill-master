"""M627-M636: laminar HB eccentric annulus, numerical (method m627.hb_annulus_eccentric).

Expected values are independent of the engine:
* the exact Newtonian eccentric-annulus flow rate (Piercy, Hooper & Winny 1933 bipolar series), written out here;
* the exact concentric HB solution of M538 (cross-engine) at a near-concentric offset (E = 0.01, effect O(E^2));
* the exact power-law scale law G ~ Q^n;
* a narrow-gap lubrication integral of the closed-form HB slot flow over the true eccentric gap.
SYNTHETIC inputs only. No measured eccentric data are available in this sandbox. Linux offscreen Qt is not desktop
acceptance. HB solves cost ~2 s each, so the number of HB evaluations here is kept small (D88 CI budget).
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
from core import hydraulics_hb_eccentric as ec  # noqa: E402
from core import method_catalogue as mc  # noqa: E402
from tests.test_m73_contracts_history import db  # noqa: E402,F401

R1, R2 = 0.0635, 0.108
PL = {"hole_id_in": 8.5, "pipe_od_in": 5.0, "eccentricity_ratio": 0.6, "length_ft": 1000.0, "flow_rate_gpm": 300.0,
      "density_ppg": 10.0, "tau0_lbf_100ft2": 0.0, "k_lbf_sn_100ft2": 0.6, "n_index": 0.6}
HB = {**PL, "tau0_lbf_100ft2": 8.0}


def newtonian_series(g, r1, r2, e, mu, terms=300):
    a, b = r2, r1
    f = (a * a - b * b + e * e) / (2 * e)
    m = math.sqrt(f * f - a * a)
    alpha = 0.5 * math.log((f + m) / (f - m))
    beta = 0.5 * math.log((f - e + m) / (f - e - m))
    tail = sum(k * math.exp(-k * (beta + alpha)) / math.sinh(k * (beta - alpha)) for k in range(1, terms))
    return math.pi * g / (8 * mu) * (a ** 4 - b ** 4 - 4 * e * e * m * m / (beta - alpha) - 8 * e * e * m * m * tail)


def hb_slot_flow_per_width(g, gap, tau0, k, n, points=4001):
    """Closed-form HB velocity between parallel plates (half-gap H), integrated by trapezoid."""
    half = gap / 2.0
    y0 = tau0 / g
    if y0 >= half:
        return 0.0
    y = np.linspace(0.0, half, points)
    edge = ((g * half - tau0) / k) ** ((n + 1) / n)
    u = k / g * n / (n + 1) * (edge - (np.maximum(g * y - tau0, 0.0) / k) ** ((n + 1) / n))
    return 2.0 * np.trapezoid(u, y)


def lubrication_flow(g, r1, r2, e, tau0, k, n, points=721):
    theta = np.linspace(0.0, 2 * np.pi, points)
    gap = np.sqrt(r2 ** 2 - (e * np.sin(theta)) ** 2) - e * np.cos(theta) - r1
    q = np.array([hb_slot_flow_per_width(g, h, tau0, k, n) for h in gap])
    return np.trapezoid(q * (r1 + gap / 2.0), theta)


# ---- physics ---------------------------------------------------------------------------------------------------------
def test_bipolar_geometry_reproduces_the_circles():
    e = 0.4 * (R2 - R1)
    c, xo, xi = ec.bipolar(R1, R2, e)
    assert c / math.sinh(xo) == pytest.approx(R2, rel=1e-14) and c / math.sinh(xi) == pytest.approx(R1, rel=1e-14)
    assert c / math.tanh(xo) - c / math.tanh(xi) == pytest.approx(e, rel=1e-12)


@pytest.mark.parametrize("ecc", [0.3, 0.9])
def test_face_shear_rates_match_a_manufactured_field(ecc):
    """u = x^2 + y^2 (symmetric in y) has |grad u| = 2 r exactly; both face families must reproduce it."""
    c, xo, xi = ec.bipolar(R1, R2, ecc * (R2 - R1))
    nx, ny = ec.FINE
    xs = np.linspace(xo, xi, nx + 1)
    dx, dy = xs[1] - xs[0], math.pi / ny
    ys = (np.arange(ny) + 0.5) * dy

    def cart(xg, yg):
        den = np.cosh(xg) - np.cos(yg)
        return c * np.sinh(xg) / den, c * np.sin(yg) / den, c / den

    xx, yy = np.meshgrid(xs, ys, indexing="xy")
    x, y, _h = cart(xx, yy)
    u = x * x + y * y
    xf, yf = 0.5 * (xx[:, 1:] + xx[:, :-1]), yy[:, 1:]
    x_a, y_a, h_xf = cart(xf, yf)
    x_b, y_b, h_yf = cart(xx[1:], 0.5 * (yy[1:] + yy[:-1]))
    gam_x, gam_y = ec.face_shear_rates(u, dx, dy, h_xf, h_yf)
    assert np.max(np.abs(gam_x / (2 * np.hypot(x_a, y_a)) - 1)) < 5e-3
    assert np.max(np.abs(gam_y / (2 * np.hypot(x_b, y_b)) - 1)) < 5e-3


@pytest.mark.parametrize("ecc", [0.3, 0.6, 0.9])
def test_newtonian_matches_the_exact_eccentric_series(ecc):
    e, mu, q = ecc * (R2 - R1), 0.05, 0.01
    sol = ec.eccentric_gradient(q, R1, R2, e, 0.0, mu, 1.0)
    assert sol["g"] == pytest.approx(q / newtonian_series(1.0, R1, R2, e, mu), rel=5e-6)
    assert sol["error_estimate"] < 2e-3


def test_error_estimate_is_the_fine_grid_difference_and_bounds_the_true_error():
    e, mu, q = 0.7 * (R2 - R1), 0.05, 0.01
    sol = ec.eccentric_gradient(q, R1, R2, e, 0.0, mu, 1.0)
    ratio = (ec.FINE[0] / ec.COARSE[0]) ** 2
    assert sol["g"] == pytest.approx(sol["g_fine"] + (sol["g_fine"] - sol["g_coarse"]) / (ratio - 1), rel=1e-14)
    assert sol["error_estimate"] == pytest.approx(abs(sol["g_fine"] - sol["g"]) / sol["g"], rel=1e-12)
    true_error = abs(sol["g"] / (q / newtonian_series(1.0, R1, R2, e, mu)) - 1)
    fine_error = abs(sol["g_fine"] / (q / newtonian_series(1.0, R1, R2, e, mu)) - 1)
    assert true_error < sol["error_estimate"] / 50 and fine_error == pytest.approx(sol["error_estimate"], rel=0.05)


def test_series_tends_to_lamb_and_eccentricity_lowers_the_gradient():
    lamb = math.pi / (8 * 0.05) * (R2 ** 4 - R1 ** 4 - (R2 ** 2 - R1 ** 2) ** 2 / math.log(R2 / R1))
    assert newtonian_series(1.0, R1, R2, 1e-4 * (R2 - R1), 0.05) == pytest.approx(lamb, rel=1e-6)
    flows = [newtonian_series(1.0, R1, R2, x * (R2 - R1), 0.05) for x in (0.1, 0.5, 0.9)]
    assert flows == sorted(flows)


def test_near_concentric_hb_matches_m538():
    q, tau0, k, n = 0.02, 3.83, 0.287, 0.6
    exact = ex.solve_gradient(q, R2, R1 / R2, tau0, k, n)
    sol = ec.eccentric_gradient(q, R1, R2, 0.01 * (R2 - R1), tau0, k, n)
    assert sol["g"] == pytest.approx(exact, rel=3e-4)


def test_power_law_scale_law_is_exact():
    a = ec.eccentric_gradient(0.01, R1, R2, 0.5 * (R2 - R1), 0.0, 0.3, 0.4)
    b = ec.eccentric_gradient(0.08, R1, R2, 0.5 * (R2 - R1), 0.0, 0.3, 0.4)
    assert b["g"] / a["g"] == pytest.approx(8.0 ** 0.4, rel=1e-8)


def test_narrow_gap_hb_matches_lubrication_integral():
    r1, r2, tau0, k, n = 0.0970, 0.1000, 2.0, 0.4, 0.6
    e = 0.5 * (r2 - r1)
    q = 0.0015
    sol = ec.eccentric_gradient(q, r1, r2, e, tau0, k, n)
    assert lubrication_flow(sol["g"], r1, r2, e, tau0, k, n) == pytest.approx(q, rel=1e-2)


# ---- evaluate --------------------------------------------------------------------------------------------------
def test_evaluate_hb_reports_ratio_below_one_decreasing_with_eccentricity():
    mild, strong = ec.evaluate({**HB, "eccentricity_ratio": 0.3}), ec.evaluate({**HB, "eccentricity_ratio": 0.8})
    for result in (mild, strong):
        assert result["status"] == ec.COMPUTED and result["regime"] == ec.LAMINAR
        assert result["error_estimate"] < ec.ERROR_LIMIT and result["warnings"]
        assert result["pressure_loss_psi"] == pytest.approx(result["gradient_psi_ft"] * 1000.0, rel=1e-12)
        conc = ex.evaluate({key: HB[key] for key in ex.UNITS})
        assert result["concentric_pressure_loss_psi"] == conc["pressure_loss_psi"]
        assert result["n_prime_concentric"] == conc["n_prime"]
    assert 0 < strong["eccentric_to_concentric"] < mild["eccentric_to_concentric"] < 1
    assert strong["re_generalised"] > mild["re_generalised"]          # lower gradient -> higher Re_G (stricter check)


@pytest.mark.parametrize("change,needle", [
    ({"density_ppg": None}, "missing: density_ppg"), ({"eccentricity_ratio": None}, "missing: eccentricity_ratio"),
    ({"eccentricity_ratio": 0.0}, "m538.hb_annulus_exact"), ({"eccentricity_ratio": 0.005}, "outside the qualified"),
    ({"eccentricity_ratio": 0.97}, "outside the qualified"), ({"n_index": 1.3}, "flow index"),
    ({"n_index": 0.15}, "flow index"),
    ({"pipe_od_in": 1.0}, "diameter ratio"), ({"pipe_od_in": 8.0}, "diameter ratio"),
    ({"flow_rate_gpm": 4000.0, "tau0_lbf_100ft2": 0.0, "k_lbf_sn_100ft2": 0.02}, "laminar only"),
    ({"tau0_lbf_100ft2": 15.0, "k_lbf_sn_100ft2": 0.05, "flow_rate_gpm": 100.0}, "Bingham number"),
])
def test_not_assessed_cases(change, needle):
    result = ec.evaluate({**PL, **change})
    assert result["status"] == ec.NOT_ASSESSED and needle in result["reason"]
    assert "pressure_loss_psi" not in result
    assert ec.summary_lines(result)[0].startswith("NOT ASSESSED")


@pytest.mark.parametrize("change", [{"pipe_od_in": 9.0}, {"eccentricity_ratio": 1.0}, {"eccentricity_ratio": -0.1},
                                    {"flow_rate_gpm": -1.0}, {"length_ft": 0.0}, {"density_ppg": "x"},
                                    {"k_lbf_sn_100ft2": float("inf")}, {"n_index": False}, {"unknown": 1}])
def test_invalid_inputs_are_refused(change):
    with pytest.raises(ec.EccentricError):
        ec.evaluate({**PL, **change})


def test_zero_flow_is_a_value():
    result = ec.evaluate({**PL, "flow_rate_gpm": 0.0})
    assert result["status"] == ec.COMPUTED and result["regime"] == ec.NO_FLOW and result["pressure_loss_psi"] == 0.0


def test_bingham_number_is_reported_and_gated():
    result = ec.evaluate(HB)
    gref = 8 * result["velocity_ft_min"] / 60.0 / (3.5 / 12.0)
    assert result["bingham_number"] == pytest.approx(8.0 / (0.6 * gref ** 0.6), rel=1e-9)
    at_limit = ec.evaluate({**HB, "tau0_lbf_100ft2": 0.6 * gref ** 0.6 * ec.BN_MAX * 0.999})
    over = ec.evaluate({**HB, "tau0_lbf_100ft2": 0.6 * gref ** 0.6 * ec.BN_MAX * 1.001})
    assert at_limit.get("reason", "").find("Bingham") < 0 and "Bingham number" in over["reason"]


def test_non_convergence_is_not_assessed(monkeypatch):
    monkeypatch.setattr(ec, "PICARD_ITER", 3)
    result = ec.evaluate(PL)
    assert result["status"] == ec.NOT_ASSESSED and "did not converge" in result["reason"]


def test_error_gate_refuses_an_unconverged_mesh(monkeypatch):
    monkeypatch.setattr(ec, "ERROR_LIMIT", 1e-9)
    result = ec.evaluate(PL)
    assert result["status"] == ec.NOT_ASSESSED and "numerical error estimate" in result["reason"]


# ---- contract, catalogue, persistence, replay, UI -------------------------------------------------------------------
def test_contract_catalogue_units_and_older_methods_unchanged():
    assert ec.METHOD_ID == "m627.hb_annulus_eccentric" and ec.METHOD_ID in hr.SERVICE_MODULES
    entry = next(e for e in mc.catalogue() if e.method_id == ec.METHOD_ID)
    assert entry.version == ec.METHOD_VERSION and entry.approval == mc.NOT_APPROVED and mc.OWNER_APPROVALS == {}
    assert "Krishna" in entry.reference and "NOT adopted" in entry.reference and "M538 unchanged" in entry.limits
    for key, unit in ec.RESULT_FIELDS:
        assert hr._unit_of(ec.METHOD_ID, key) == unit and unit in hr.FIELD_TOLERANCES
    assert "SCREENING" in ec.LABEL and "not validated against measurements" in ec.LABEL
    assert ex.METHOD_VERSION == "M538 Herschel-Bulkley concentric annulus exact laminar v1"


def test_save_replay_tamper(db):  # noqa: F811
    result = ec.evaluate(PL)
    case = ec.save_case(db, result, well_id=db.test_well_id)
    entry = next(e for e in ch.load_history(db, sources=["Calculation case"]) if e.record_id == case["id"])
    assert ch.recalculate_entry(entry, db)["status"] == "MATCH"
    inputs, _results = ec.case_payload(result)
    inputs["eccentricity_ratio"]["value"] = 0.7
    with pytest.raises(ec.IntegrityError):
        ec.replay_results(inputs)
    with pytest.raises(ValueError):
        ec.save_case(db, ec.evaluate({**PL, "density_ppg": None}), well_id=db.test_well_id)


def test_w13_eccentric_dialog_runs_and_refuses_bad_geometry(db):  # noqa: F811
    from PySide6 import QtWidgets
    from PySide6.QtCore import QCoreApplication, QEvent

    from tabs.w13_Engineering_Calculator import EngineeringCalculatorTab

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    tab = EngineeringCalculatorTab(db)
    dialog = None
    try:
        tab.on_well_changed(db.test_well_id, {"name": "SYN-C-01"})
        assert "🧮 HB Annulus eccentric (laminar)" in [b.text() for b in tab.findChildren(QtWidgets.QPushButton)]
        dialog = tab.hy_hb_eccentric_dialog()
        assert dialog.findChild(QtWidgets.QLabel, "m627_banner") is not None
        assert all(not edit.text() for edit in dialog.edits.values())                  # nothing is defaulted
        first = dialog.run()
        assert first["status"] == ec.NOT_ASSESSED and not dialog.save_btn.isEnabled()
        for key, value in PL.items():
            dialog.set_value(key, value)
        result = dialog.run()
        assert result["status"] == ec.COMPUTED and "eccentric / concentric" in dialog.summary.text()
        case = dialog.save()
        assert case is not None and "Saved as calculation case" in dialog.summary.text()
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

    src = inspect.getsource(EngineeringCalculatorTab.hy_hb_eccentric_dialog)
    assert 'well_id=getattr(self, "current_well_id", None)' in src
    assert "math." not in src and "**" not in src
