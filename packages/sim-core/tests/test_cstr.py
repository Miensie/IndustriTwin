"""Validation de M3 : état stationnaire, transitoire analytique, conservation."""

import numpy as np
from sim_core.models import CSTR
from sim_core.models.cstr import rate_constant
from sim_core.solver import SolverSettings, simulate

TIGHT = SolverSettings(rtol=1e-10, atol=1e-8, horizon_s=20_000.0)


def defaults() -> dict[str, float]:
    return {v.name: v.default for v in CSTR.parameters}


def test_steady_state_matches_closed_form() -> None:
    p = defaults()
    k, tau = rate_constant(p), p["V"] / p["F"]
    result = simulate(CSTR, settings=TIGHT)
    assert result.status == "converged"
    np.testing.assert_allclose(result.series["C_A"][-1], p["C_A0"] / (1 + k * tau), rtol=1e-6)


def test_transient_matches_analytic_solution() -> None:
    # C_A(t) = C_ss + (C_A(0) - C_ss) e^{-(1/τ + k) t}
    p = defaults()
    k, tau = rate_constant(p), p["V"] / p["F"]
    c_ss = p["C_A0"] / (1 + k * tau)
    c0 = 500.0
    result = simulate(CSTR, initial_state={"C_A": c0, "C_B": 0.0}, settings=TIGHT)
    expected = c_ss + (c0 - c_ss) * np.exp(-(1 / tau + k) * result.time_s)
    np.testing.assert_allclose(result.series["C_A"], expected, rtol=1e-6, atol=1e-6)


def test_total_concentration_reaches_feed() -> None:
    p = defaults()
    result = simulate(CSTR, settings=TIGHT)
    total = result.series["C_A"] + result.series["C_B"]
    np.testing.assert_allclose(total[-1], p["C_A0"], rtol=1e-6)


def test_total_concentration_follows_dilution() -> None:
    # d(C_A + C_B)/dt = (F/V)(C_A0 - (C_A + C_B)) : la réaction ne crée ni ne détruit de matière.
    p = defaults()
    result = simulate(CSTR, settings=TIGHT)
    total = result.series["C_A"] + result.series["C_B"]
    expected = p["C_A0"] * (1 - np.exp(-p["F"] / p["V"] * result.time_s))
    np.testing.assert_allclose(total, expected, rtol=1e-6, atol=1e-6)


def test_temperature_outside_validated_range_warns() -> None:
    result = simulate(CSTR, {"T": 700.0}, settings=TIGHT)
    assert [w.variable for w in result.warnings] == ["T"]
