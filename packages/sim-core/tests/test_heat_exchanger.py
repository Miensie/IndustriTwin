"""Validation de M2 (docs/03 §4) : formules ε-NTU, limite C_r → 1, Q ≤ Q_max, bilans, profil."""

import math

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from scipy.integrate import solve_ivp
from sim_core.models import HEAT_EXCHANGER, LIBRARY
from sim_core.models.heat_exchanger import effectiveness, solve
from sim_core.solver import ParameterError, SolverSettings, simulate, validate

DEFAULTS = {v.name: v.default for v in HEAT_EXCHANGER.parameters}


def textbook(ntu: float, cr: float) -> float:
    """Formule ε-NTU contre-courant telle qu'imprimée (docs/03), sans réécriture."""
    if cr == 1.0:
        return ntu / (1 + ntu)
    e = math.exp(-ntu * (1 - cr))
    return (1 - e) / (1 - cr * e)


@pytest.mark.parametrize("ntu", [0.1, 0.5, 1.0, 2.0, 5.0])
@pytest.mark.parametrize("cr", [0.0, 0.25, 0.5, 0.75, 0.9, 1.0])
def test_effectiveness_matches_the_printed_formula(ntu: float, cr: float) -> None:
    assert effectiveness(ntu, cr) == pytest.approx(textbook(ntu, cr), rel=1e-12)


def test_known_values() -> None:
    assert effectiveness(1.0, 0.0) == pytest.approx(1 - math.exp(-1), rel=1e-12)  # C_r = 0
    assert effectiveness(1.0, 1.0) == 0.5


@pytest.mark.parametrize("ntu", [0.1, 1.0, 10.0])
def test_limit_cr_to_one_is_continuous(ntu: float) -> None:
    limit = ntu / (1 + ntu)
    for delta in (1e-3, 1e-6, 1e-9, 1e-12, 1e-15):
        assert effectiveness(ntu, 1 - delta) == pytest.approx(limit, abs=2 * delta + 1e-14)


temperatures = st.floats(274.0, 372.0)
flows = st.floats(1e-3, 10.0)
capacities = st.floats(500.0, 5000.0)


@settings(max_examples=200, deadline=None)
@given(
    temperatures,
    flows,
    capacities,
    temperatures,
    flows,
    capacities,
    st.floats(0.0, 1e5),
    st.floats(0.1, 20.0),
)
def test_balances_and_profile_ends(
    t_h: float,
    m_h: float,
    cp_h: float,
    t_c: float,
    m_c: float,
    cp_c: float,
    ua: float,
    length: float,
) -> None:
    p = {
        "T_h_in": t_h,
        "m_dot_h": m_h,
        "cp_h": cp_h,
        "T_c_in": t_c,
        "m_dot_c": m_c,
        "cp_c": cp_c,
        "UA": ua,
        "L": length,
    }
    sol = solve(p, 51)
    out = sol.outputs
    c_h, c_c = m_h * cp_h, m_c * cp_c
    q_max = min(c_h, c_c) * abs(t_h - t_c)
    assert 0.0 <= out["epsilon"] <= 1.0
    assert abs(out["Q"]) <= q_max * (1 + 1e-12) + 1e-9
    # Bilans : le chaud cède exactement ce que le froid reçoit.
    assert c_h * (t_h - out["T_h_out"]) == pytest.approx(out["Q"], rel=1e-9, abs=1e-6)
    assert c_c * (out["T_c_out"] - t_c) == pytest.approx(out["Q"], rel=1e-9, abs=1e-6)
    # Le profil exact rejoint, aux deux extrémités, les sorties données par ε-NTU.
    th, tc = sol.profiles["T_h"], sol.profiles["T_c"]
    assert th[0] == pytest.approx(t_h, abs=1e-9)
    assert th[-1] == pytest.approx(out["T_h_out"], abs=1e-6)
    assert tc[0] == pytest.approx(out["T_c_out"], abs=1e-9)
    assert tc[-1] == pytest.approx(t_c, abs=1e-6)


@pytest.mark.parametrize("m_dot_c", [0.8, 0.5, 0.3])  # C_c > C_h, C_c = C_h, C_c < C_h
def test_profile_matches_an_independent_numerical_integration(m_dot_c: float) -> None:
    p = DEFAULTS | {"m_dot_c": m_dot_c}
    sol = solve(p, 101)
    c_h, c_c, ua_l = p["m_dot_h"] * p["cp_h"], m_dot_c * p["cp_c"], p["UA"] / p["L"]

    def rhs(_x: float, y: np.ndarray) -> list[float]:
        q = ua_l * (y[0] - y[1])
        return [-q / c_h, -q / c_c]

    num = solve_ivp(
        rhs,
        (0, p["L"]),
        [p["T_h_in"], sol.outputs["T_c_out"]],
        method="DOP853",
        t_eval=sol.position_m,
        rtol=1e-12,
        atol=1e-12,
    )
    assert num.success
    np.testing.assert_allclose(num.y[0], sol.profiles["T_h"], atol=1e-8)
    np.testing.assert_allclose(num.y[1], sol.profiles["T_c"], atol=1e-8)
    assert np.all(np.diff(sol.profiles["T_h"]) < 0) and np.all(np.diff(sol.profiles["T_c"]) < 0)


def test_simulate_runs_the_steady_model() -> None:
    assert LIBRARY["counterflow-exchanger"] is HEAT_EXCHANGER
    result = simulate(HEAT_EXCHANGER, settings=SolverSettings(n_points=11))
    assert result.status == "converged" and result.warnings == ()
    assert result.time_s.size == 0 and result.position_m is not None
    assert result.position_m[-1] == DEFAULTS["L"] and len(result.series["T_h"]) == 11
    assert result.outputs["Q"] > 0 and len(result.fingerprint) == 64


def test_out_of_domain_inputs_warn_and_initial_states_are_refused() -> None:
    result = simulate(HEAT_EXCHANGER, {"T_h_in": 420.0})
    assert {w.variable for w in result.warnings} == {"T_h_in", "T_h"}
    with pytest.raises(ParameterError, match="variable d'état inconnu"):
        validate(HEAT_EXCHANGER, initial_state={"T_h": 300.0})
