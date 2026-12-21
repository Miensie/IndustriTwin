"""Cinétique chimique : vérification contre les références du cours (§4.3 à §4.5)."""

from typing import Any

import numpy as np
import pytest
from pydantic import ValidationError
from sim_core.kinetics import R_GAS, kissinger, simulate_kinetics
from sim_core.spec import (
    Kinetics,
    Law,
    ModelSpec,
    Quantity,
    Reaction,
    Source,
    SpeciesThreshold,
    Study,
    assess,
    simulate_spec,
    stoichiometry,
    sweep,
    with_value,
)


def q(value: float, unit: str) -> Quantity:
    return Quantity(value=value, unit=unit, source=Source.ILLUSTRATIVE)


def law(expression: str, unit: str = "mol/m**3/s", **parameters: Quantity) -> Law:
    return Law(expression=expression, unit=unit, parameters=parameters, source=Source.USER)


def spec(horizon: float, n_points: int = 101, **model: Any) -> ModelSpec:
    fields = {"unit": "mol/m**3", "temperature": q(25.0, "degC")} | model
    study = Study(horizon=q(horizon, "s"), rtol=1e-10, atol=1e-12, n_points=n_points)
    return ModelSpec(model=Kinetics.model_validate(fields), study=study)


def test_stoichiometry_parsing() -> None:
    assert stoichiometry("A + 2 B -> C") == {"A": -1.0, "B": -2.0, "C": 1.0}
    assert stoichiometry("R + M -> R") == {"M": -1.0}
    assert stoichiometry("-> alpha") == {"alpha": 1.0}
    assert stoichiometry("2 R -> P") == {"R": -2.0, "P": 1.0}


def test_consecutive_reactions_match_the_analytical_intermediate() -> None:
    """§4.3 : A → B → C, B(t) = A₀ k₁/(k₂ - k₁) (e^(-k₁t) - e^(-k₂t))."""
    k1, k2, a0 = 2e-3, 5e-4, 10.0
    s = spec(
        4000.0,
        species={"A": q(a0, "mol/m**3"), "B": q(0.0, "mol/m**3"), "C": q(0.0, "mol/m**3")},
        reactions=(
            Reaction(equation="A -> B", rate=law("k1 * A", k1=q(k1, "1/s"))),
            Reaction(equation="B -> C", rate=law("k2 * B", k2=q(k2, "1/s"))),
        ),
    )
    r = simulate_kinetics(s)
    t = r.time_s
    exact = a0 * k1 / (k2 - k1) * (np.exp(-k1 * t) - np.exp(-k2 * t))
    np.testing.assert_allclose(r.series["B"], exact, atol=1e-7)
    np.testing.assert_allclose(r.series["A"] + r.series["B"] + r.series["C"], a0, rtol=1e-9)


def test_nth_order_cure_matches_its_closed_form() -> None:
    """§4.4, Kamal-Sourour sans terme autocatalytique : dalpha/dt = k (1 - alpha)^n."""
    k, n = 1e-3, 1.5
    s = spec(
        3000.0,
        unit="dimensionless",
        species={"alpha": q(0.0, "dimensionless")},
        reactions=(
            Reaction(
                equation="-> alpha",
                rate=law(
                    "(k1 + k2 * alpha**m) * (1 - alpha)**n",
                    "1/s",
                    k1=q(k, "1/s"),
                    k2=q(0.0, "1/s"),
                    m=q(1.0, "dimensionless"),
                    n=q(n, "dimensionless"),
                ),
            ),
        ),
    )
    r = simulate_kinetics(s)
    exact = 1 - (1 - (1 - n) * k * r.time_s) ** (1 / (1 - n))
    np.testing.assert_allclose(r.series["alpha"], exact, atol=1e-8)


def test_full_radical_mechanism_agrees_with_the_steady_state_approximation() -> None:
    """§4.5 : mécanisme complet (raide, radicaux) contre l'approximation de l'état quasi
    stationnaire, M(t) = M₀ exp(-kp √(kd I₀/kt) (2/kd)(1 - e^(-kd t/2)))."""
    kd, kp, kt, i0, m0 = 1e-5, 0.1, 1e4, 10.0, 5000.0
    second_order = "m**3/(mol*s)"
    s = spec(
        1e5,
        species={
            "I": q(i0, "mol/m**3"),
            "Rad": q(0.0, "mol/m**3"),
            "M": q(m0, "mol/m**3"),
            "P": q(0.0, "mol/m**3"),
        },
        reactions=(
            Reaction(equation="I -> 2 Rad", rate=law("kd * I", kd=q(kd, "1/s"))),
            Reaction(equation="Rad + M -> Rad", rate=law("kp * Rad * M", kp=q(kp, second_order))),
            Reaction(equation="2 Rad -> P", rate=law("kt * Rad**2", kt=q(kt, second_order))),
        ),
    )
    r = simulate_kinetics(s)
    t = r.time_s
    aeqs = m0 * np.exp(-kp * np.sqrt(kd * i0 / kt) * (2 / kd) * (1 - np.exp(-kd * t / 2)))
    np.testing.assert_allclose(r.series["M"][10:], aeqs[10:], rtol=2e-3)
    assert r.stats.method == "BDF"


def _first_order_ramp(beta_k_per_min: float, ea: float, a: float) -> ModelSpec:
    return spec(
        9000.0,
        n_points=10000,
        species={"A": q(1.0, "mol/m**3"), "B": q(0.0, "mol/m**3")},
        reactions=(
            Reaction(
                equation="A -> B",
                rate=law("A0 * exp(-Ea / (R * T)) * A", A0=q(a, "1/s"), Ea=q(ea, "J/mol")),
            ),
        ),
        temperature=Law(
            expression="T0 + beta * t",
            unit="K",
            parameters={"T0": q(300.0, "K"), "beta": q(beta_k_per_min, "K/min")},
            source=Source.USER,
        ),
    )


def test_kissinger_recovers_the_imposed_activation_energy() -> None:
    """§4.4 : DSC simulée à quatre vitesses de chauffe ; Kissinger doit retrouver Ea et A."""
    ea, a = 100e3, 1e10
    betas = [2.0, 5.0, 10.0, 20.0]  # K/min
    runs = sweep(_first_order_ramp(1.0, ea, a), "model.temperature.parameters.beta", betas)
    peaks = []
    for _, r in runs:
        temp = r.series["T"]
        rate = a * np.exp(-ea / (R_GAS * temp)) * r.series["A"]
        i = int(np.argmax(rate))
        # sommet de la parabole passant par les trois points autour du maximum
        y0, y1, y2 = rate[i - 1 : i + 2]
        dt = temp[i + 1] - temp[i]
        peaks.append(temp[i] + 0.5 * dt * (y0 - y2) / (y0 - 2 * y1 + y2))
    result = kissinger(np.array(betas) / 60.0, peaks)
    assert result.activation_energy == pytest.approx(ea, rel=2e-3)
    assert result.pre_exponential == pytest.approx(a, rel=0.05)
    assert result.r_squared > 0.9999


def test_conversion_threshold_time() -> None:
    k = 1e-3
    s = spec(
        5000.0,
        species={"A": q(1.0, "mol/m**3")},
        reactions=(Reaction(equation="A ->", rate=law("k * A", k=q(k, "1/s"))),),
        threshold=SpeciesThreshold(species="A", value=q(0.1, "mol/m**3")),
    )
    assert simulate_spec(s).outputs["t_threshold"] == pytest.approx(np.log(10) / k, rel=1e-6)


def test_isothermal_sweep_follows_arrhenius() -> None:
    s = spec(
        10.0,
        species={"A": q(1.0, "mol/m**3")},
        reactions=(
            Reaction(
                equation="A ->",
                rate=law("A0 * exp(-Ea / (R * T)) * A", A0=q(1e10, "1/s"), Ea=q(80.0, "kJ/mol")),
            ),
        ),
    )
    for temp_c, r in sweep(s, "model.temperature", [60.0, 80.0]):
        k = 1e10 * np.exp(-80e3 / (R_GAS * (temp_c + 273.15)))
        assert r.series["A"][-1] == pytest.approx(np.exp(-k * 10.0), rel=1e-6)


def test_with_value_only_targets_quantities() -> None:
    s = spec(
        1.0,
        species={"A": q(1.0, "mol/m**3")},
        reactions=(Reaction(equation="A ->", rate=law("k * A", k=q(1.0, "1/s"))),),
    )
    changed = with_value(s, "model.species.A", 2.0)
    assert isinstance(changed.model, Kinetics)
    assert changed.model.species["A"].value == 2.0
    assert changed.model.species["A"].source is Source.USER
    with pytest.raises(ValueError, match="grandeur"):
        with_value(s, "model.unit", 1.0)


def test_confidence_lists_illustrative_values() -> None:
    s = spec(
        1.0,
        species={"A": q(1.0, "mol/m**3")},
        reactions=(Reaction(equation="A ->", rate=law("k * A", k=q(1.0, "1/s"))),),
    )
    reasons = assess(s).reasons
    assert "model.species.A : valeur illustrative" in reasons
    assert "model.temperature : valeur illustrative" in reasons


@pytest.mark.parametrize(
    "model",
    [
        {"reactions": ({"equation": "A -> X", "rate": law("k * A", k=q(1.0, "1/s"))},)},
        {"reactions": ({"equation": "A = B", "rate": law("k * A", k=q(1.0, "1/s"))},)},
        {"reactions": ({"equation": "A ->", "rate": law("A")},)},  # dimension fausse
        {"species": {"T": q(1.0, "mol/m**3")}},
        {"threshold": {"species": "Z", "value": q(1.0, "mol/m**3")}},
        {"temperature": {"expression": "T0 + t", "unit": "K", "source": "user"}},
    ],
)
def test_ill_posed_networks_are_refused(model: dict[str, Any]) -> None:
    base: dict[str, Any] = {
        "species": {"A": q(1.0, "mol/m**3")},
        "reactions": (Reaction(equation="A ->", rate=law("k * A", k=q(1.0, "1/s"))),),
    }
    with pytest.raises(ValidationError):
        spec(1.0, **(base | model))
