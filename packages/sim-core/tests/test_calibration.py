"""Données, calage et incertitudes : paramètres connus retrouvés sur données synthétiques."""

import numpy as np
import pytest
from sim_core.calibration import Observation, calibrate, propagate, read_csv
from sim_core.spec import (
    Kinetics,
    Law,
    ModelSpec,
    Quantity,
    Reaction,
    Source,
    Study,
    quantity_at,
    simulate_spec,
)

K1, K2 = "model.reactions.0.rate.parameters.k1", "model.reactions.1.rate.parameters.k2"


def q(value: float, unit: str) -> Quantity:
    return Quantity(value=value, unit=unit, source=Source.ILLUSTRATIVE)


def chain(k1: float, k2: float) -> ModelSpec:
    def law(expr: str, name: str, k: float) -> Law:
        return Law(
            expression=expr, unit="mol/m**3/s", parameters={name: q(k, "1/s")}, source=Source.USER
        )

    model = Kinetics(
        unit="mol/m**3",
        temperature=q(25.0, "degC"),
        species={"A": q(10.0, "mol/m**3"), "B": q(0.0, "mol/m**3"), "C": q(0.0, "mol/m**3")},
        reactions=(
            Reaction(equation="A -> B", rate=law("k1 * A", "k1", k1)),
            Reaction(equation="B -> C", rate=law("k2 * B", "k2", k2)),
        ),
    )
    return ModelSpec(model=model, study=Study(horizon=q(4000.0, "s"), rtol=1e-9, atol=1e-11))


def measured(noise: float, seed: int = 1) -> list[Observation]:
    truth = simulate_spec(chain(2e-3, 5e-4))
    t = np.linspace(100.0, 4000.0, 30)
    rng = np.random.default_rng(seed)
    return [
        Observation(
            n, t, np.interp(t, truth.time_s, truth.series[n]) + rng.normal(0, noise, 30), "mol/m**3"
        )
        for n in ("A", "B")
    ]


def test_exact_data_recovers_the_rate_constants() -> None:
    fit = calibrate(chain(1e-3, 1e-3), [K1, K2], measured(0.0), "essai-synthétique")
    np.testing.assert_allclose(fit.values, [2e-3, 5e-4], rtol=1e-3)
    assert fit.success and fit.rmse < 1e-3


def test_noisy_data_gives_honest_confidence_intervals() -> None:
    fit = calibrate(chain(1e-3, 1e-3), [K1, K2], measured(0.05), "essai-bruité")
    for (lo, hi), true in zip(fit.confidence_95, [2e-3, 5e-4], strict=True):
        assert lo < true < hi
    assert fit.rmse == pytest.approx(0.05, rel=0.3)  # retrouve le bruit imposé
    assert fit.correlation.shape == (2, 2) and abs(fit.correlation[0, 1]) < 1


def test_calibrated_values_are_marked_as_coming_from_the_dataset() -> None:
    fit = calibrate(chain(1e-3, 1e-3), [K1], measured(0.0)[:1], "lot-42")
    k = quantity_at(fit.spec, K1)
    assert k.source is Source.DATASET and k.reference == "calage sur lot-42"


def test_bounds_are_respected() -> None:
    fit = calibrate(chain(1e-3, 1e-3), [K1], measured(0.0), "x", bounds={K1: (0.0, 1.5e-3)})
    assert fit.values[0] <= 1.5e-3


@pytest.mark.parametrize(
    ("observations", "match"),
    [
        ([Observation("Z", np.array([1.0, 2, 3]), np.ones(3), "mol/m**3")], "série"),
        ([Observation("A", np.array([1.0, 2, 3]), np.ones(3), "K")], "incompatible"),
        ([Observation("A", np.array([1.0, 2, 9e9]), np.ones(3), "mol/m**3")], "horizon"),
        ([Observation("A", np.array([1.0]), np.ones(1), "mol/m**3")], "davantage"),
    ],
)
def test_bad_observations_are_refused(observations: list[Observation], match: str) -> None:
    with pytest.raises(ValueError, match=match):
        calibrate(chain(1e-3, 1e-3), [K1], observations, "x")


def test_csv_round_trip_with_units_and_french_decimals() -> None:
    obs = read_csv("t [min];A [mmol/L];B [mol/m**3]\n1;5,0;\n2;4,5;0,5\n")
    assert [o.series for o in obs] == ["A", "B"]
    np.testing.assert_allclose(obs[0].time_s, [60.0, 120.0])
    assert obs[0].unit == "mmol/L" and obs[1].values.tolist() == [0.5]  # cellule vide ignorée
    assert read_csv("t [s],A [mol/m**3]\n0,1.5\n")[0].values.tolist() == [1.5]


@pytest.mark.parametrize(
    ("text", "match"),
    [
        ("t,A [K]\n1,2\n", "nom \\[unité\\]"),
        ("t [s],A [bidule]\n1,2\n", "unité inconnue"),
        ("t [K],A [K]\n1,2\n", "temps"),
        ("t [s],A [K]\n2,1\n1,1\n", "croissants"),
        ("t [s],A [K]\n1,abc\n", "nombre"),
        ("t [s],A [K]\n", "au moins une ligne"),
    ],
)
def test_malformed_csv_is_refused(text: str, match: str) -> None:
    with pytest.raises(ValueError, match=match):
        read_csv(text)


def decay() -> ModelSpec:
    rate = Law(
        expression="k * A", unit="mol/m**3/s", parameters={"k": q(1e-3, "1/s")}, source=Source.USER
    )
    model = Kinetics(
        unit="mol/m**3",
        temperature=q(25.0, "degC"),
        species={"A": q(10.0, "mol/m**3")},
        reactions=(Reaction(equation="A ->", rate=rate),),
    )
    return ModelSpec(model=model, study=Study(horizon=q(2000.0, "s"), n_points=11))


def test_monte_carlo_matches_linear_propagation() -> None:
    """A(t) = A0 exp(-k t), k ~ N(k0, s) : écart type ≈ A t s (1er ordre), à l'erreur MC près."""
    k = "model.reactions.0.rate.parameters.k"
    band = propagate(decay(), {k: 5e-5}, samples=300, seed=3)
    t, a = band.time_s[-1], band.series["A"]
    expected_sd = 10.0 * np.exp(-1e-3 * t) * t * 5e-5
    assert (a.p975[-1] - a.p025[-1]) / (2 * 1.96) == pytest.approx(expected_sd, rel=0.15)
    assert a.p50[-1] == pytest.approx(10.0 * np.exp(-1e-3 * t), rel=0.01)
    assert band.failed == 0 and band.runs == 300
    again = propagate(decay(), {k: 5e-5}, samples=10, seed=3)
    first = propagate(decay(), {k: 5e-5}, samples=10, seed=3)
    np.testing.assert_array_equal(again.series["A"].mean, first.series["A"].mean)


def test_propagation_refuses_bad_settings() -> None:
    with pytest.raises(ValueError, match="tirages"):
        propagate(chain(1e-3, 1e-3), {K1: 1e-5}, samples=5)
    with pytest.raises(ValueError, match="écarts types"):
        propagate(chain(1e-3, 1e-3), {K1: -1.0})
    with pytest.raises(ValueError, match="chemin introuvable"):
        propagate(chain(1e-3, 1e-3), {"model.nope": 1.0})
