"""M609: executable reproduction of the Krishna et al. 2025 (EPJ Plus 140:1115, CC BY 4.0) audit findings K2-K6.

The paper's Eq 11 / Eq 13 and the Appendix 1 code variant are restated here (no DrillMaster engine uses them). The
expected values come from the paper's worked example (C1 = 23.4791, Qp = 0.002314 m3/s) and from the exact Lamb
concentric annulus solution, i.e. independently of this restatement.
"""
import math

import pytest

K, TAU0, N_IDX, ECC, R1, R2, DPDX = 1.16, 9.33, 0.35, 0.0058, 0.035, 0.045, 3000.0


def _bracket(y, c1, g, k, t0, n, third):
    x = g / (c1 - t0)
    return (y - n * x * y ** 2 / 2 + n * (n + 1) / 2 * x ** 2 * y ** 3 / third
            - n * (n + 1) * (n + 2) / 6 * x ** 3 * y ** 4 / 4)


def _u(y, c1, g, k, t0, n, third=3.0):
    return ((c1 - t0) / k) ** (1 / n) * _bracket(y, c1, g, k, t0, n, third)


def _q(h, c1, g, k, t0, n):
    x = g / (c1 - t0)
    return 6.28 * ((c1 - t0) / k) ** (1 / n) * (
        h ** 3 / 3 - n * x * h ** 4 / 8 + n * (n + 1) / 2 * x ** 2 * h ** 5 / 15
        - n * (n + 1) * (n + 2) / 6 * x ** 3 * h ** 6 / 24)


def _c1(h, g, k, t0, n, third=3.0):
    """Real root C1 > tau0 of u(h) = 0 (bisection on a log grid; the paper reports one real root)."""
    roots = []
    grid = [t0 + 10 ** (e / 200.0) for e in range(-1200, 1200)]
    vals = [_bracket(h, c, g, k, t0, n, third) for c in grid]
    for a, b, fa, fb in zip(grid, grid[1:], vals, vals[1:]):
        if fa * fb < 0:
            for _ in range(200):
                m = 0.5 * (a + b)
                if _bracket(h, a, g, k, t0, n, third) * _bracket(h, m, g, k, t0, n, third) <= 0:
                    b = m
                else:
                    a = m
            roots.append(0.5 * (a + b))
    assert len(roots) == 1
    return roots[0]


def _gap(theta_deg):
    th = math.radians(theta_deg)
    return math.sqrt(R2 ** 2 - ECC ** 2 * math.sin(th) ** 2) - R1 + ECC * math.cos(th)


def test_gap_at_theta_zero_is_the_widest_gap():
    assert _gap(0.0) == pytest.approx(R2 - R1 + ECC, abs=1e-15)
    assert round(_gap(0.0), 4) == 0.0158
    assert _gap(0.0) > _gap(90.0) > _gap(180.0)


def test_worked_example_needs_code_variant():
    h = 0.0158
    c1_code = _c1(h, DPDX, K, TAU0, N_IDX, third=2.0)
    assert c1_code == pytest.approx(23.4791, abs=5e-4)          # paper Appendix 1
    assert _q(h, c1_code, DPDX, K, TAU0, N_IDX) == pytest.approx(0.002314, rel=1e-3)
    c1_eq11 = _c1(h, DPDX, K, TAU0, N_IDX, third=3.0)
    assert c1_eq11 == pytest.approx(25.5102, abs=5e-4)          # Eq 11 as printed gives a different root
    assert _q(h, c1_eq11, DPDX, K, TAU0, N_IDX) / 0.002314 > 2.5


def test_series_is_expansion_of_minus_n_not_one_over_n():
    n, x = N_IDX, 0.01
    series = 1 - n * x + n * (n + 1) / 2 * x ** 2 - n * (n + 1) * (n + 2) / 6 * x ** 3
    assert series == pytest.approx((1 + x) ** (-n), abs=1e-8)       # 4th-order remainder ~1.6e-9
    assert abs(series - (1 + x) ** (1 / n)) > 0.02


def test_profile_violates_momentum_in_newtonian_limit():
    g, mu, h = 1000.0, 0.05, 0.01
    c1 = _c1(h, g, mu, 0.0, 1.0)
    d = h * 1e-4
    curvature = [mu * (_u(y + d, c1, g, mu, 0.0, 1.0) - 2 * _u(y, c1, g, mu, 0.0, 1.0)
                       + _u(y - d, c1, g, mu, 0.0, 1.0)) / d ** 2 for y in (0.2 * h, 0.5 * h, 0.8 * h)]
    assert max(curvature) - min(curvature) > 2000.0             # exact Newtonian slot: constant
    assert curvature[0] == pytest.approx(-667, abs=2) and curvature[2] == pytest.approx(-3453, abs=5)


@pytest.mark.parametrize("r1,r2,ratio", [(0.035, 0.045, 0.237), (0.025, 0.05, 0.628), (0.0127, 0.1, 1.385)])
def test_concentric_newtonian_limit_differs_from_lamb(r1, r2, ratio):
    mu, g = 0.05, 1000.0
    lamb = math.pi * g / (8 * mu) * (r2 ** 4 - r1 ** 4 - (r2 ** 2 - r1 ** 2) ** 2 / math.log(r2 / r1))
    h = r2 - r1
    q = _q(h, _c1(h, g, mu, 0.0, 1.0), g, mu, 0.0, 1.0)
    assert q / lamb == pytest.approx(ratio, abs=2e-3)
