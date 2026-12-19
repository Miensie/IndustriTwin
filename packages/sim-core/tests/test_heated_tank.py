"""Validation de M1 contre la solution analytique (paramètres constants)."""

import numpy as np
from hypothesis import given, settings
from hypothesis import strategies as st
from scipy.integrate import simpson
from sim_core.models import HEATED_TANK
from sim_core.solver import MAX_POINTS, SolverSettings, simulate

TIGHT = SolverSettings(rtol=1e-10, atol=1e-10, method="DOP853")


def analytic(t: np.ndarray, p: dict[str, float], t0: float) -> np.ndarray:
    # dT/dt = a - b T  ⇒  T(t) = T0 + (a - b T0) (1 - e^{-bt}) / b, écrit avec expm1 pour
    # rester exact quand b → 0 (limite : T0 + a t).
    mc = p["m"] * p["cp"]
    b = (p["m_dot_in"] * p["cp"] + p["UA"]) / mc
    a = (
        p["m_dot_in"] * p["cp"] * p["T_in"] + p["Q_heat"] + p["UA"] * p["T_amb"] - p["Q_cool"]
    ) / mc
    growth = t if b == 0 else -np.expm1(-b * t) / b
    return np.asarray(t0 + (a - b * t0) * growth, dtype=np.float64)


def defaults() -> dict[str, float]:
    return {v.name: v.default for v in HEATED_TANK.parameters}


def test_default_run_matches_analytic_solution() -> None:
    result = simulate(HEATED_TANK, settings=TIGHT)
    assert result.status == "converged"
    expected = analytic(result.time_s, defaults(), 293.15)
    np.testing.assert_allclose(result.series["T"], expected, rtol=1e-6)


@settings(max_examples=40, deadline=None)
@given(
    m_dot=st.floats(0.0, 5.0),
    q_heat=st.floats(0.0, 2e5),
    q_cool=st.floats(0.0, 2e5),
    ua=st.floats(0.0, 5e3),
    t0=st.floats(280.0, 360.0),
)
def test_matches_analytic_solution_over_parameter_space(
    m_dot: float, q_heat: float, q_cool: float, ua: float, t0: float
) -> None:
    p = defaults() | {"m_dot_in": m_dot, "Q_heat": q_heat, "Q_cool": q_cool, "UA": ua}
    result = simulate(HEATED_TANK, p, {"T": t0}, TIGHT)
    assert result.status == "converged"
    np.testing.assert_allclose(result.series["T"], analytic(result.time_s, p, t0), rtol=1e-6)


def test_energy_balance_closes() -> None:
    # m cp (T(t) - T0) doit égaler l'intégrale des flux entrants moins sortants.
    p = defaults()
    result = simulate(
        HEATED_TANK,
        settings=SolverSettings(rtol=1e-10, atol=1e-10, method="DOP853", n_points=MAX_POINTS),
    )
    temp = result.series["T"]
    flux = (
        p["m_dot_in"] * p["cp"] * (p["T_in"] - temp)
        + p["Q_heat"]
        - p["UA"] * (temp - p["T_amb"])
        - p["Q_cool"]
    )
    stored = p["m"] * p["cp"] * (temp[-1] - temp[0])
    exchanged = simpson(flux, x=result.time_s)
    assert abs(stored - exchanged) <= 1e-6 * abs(stored)


def test_leaving_liquid_domain_raises_warning() -> None:
    result = simulate(HEATED_TANK, {"Q_heat": 5e6, "m_dot_in": 0.0, "UA": 0.0})
    assert result.status == "converged"
    assert any(w.variable == "T" for w in result.warnings)


def test_default_run_has_no_warning() -> None:
    assert simulate(HEATED_TANK).warnings == ()
