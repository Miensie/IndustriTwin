"""Moteur 1D de conduction : vérification contre les solutions exactes du cours (§5.2 à §5.4)."""

from typing import Any

import numpy as np
import pytest
from pydantic import ValidationError
from scipy.optimize import brentq
from scipy.special import j0, j1
from sim_core.contract import RunResult
from sim_core.heat1d import convergence_study, simulate_heat1d
from sim_core.solver import ParameterError
from sim_core.spec import (
    Boundary,
    Heat1D,
    ModelSpec,
    Quantity,
    Source,
    Study,
    TemperatureDependent,
    Threshold,
    assess,
    simulate_spec,
)

# Granulé de PE refroidi dans l'eau (§5.4) : valeurs de test, pas des données réelles.
R, K, RHO, CP, H = 1.5e-3, 0.4, 950.0, 2000.0, 500.0
T0, T_INF = 230.0, 20.0  # °C
ALPHA = K / (RHO * CP)
BI = H * R / K


def q(value: float, unit: str) -> Quantity:
    return Quantity(value=value, unit=unit, source=Source.ILLUSTRATIVE)


def spec(geometry: str = "sphere", horizon: float = 5.0, **model: Any) -> ModelSpec:
    fields = {
        "geometry": geometry,
        "size": q(R * 1e3, "mm"),
        "conductivity": q(K, "W/(m*K)"),
        "density": q(RHO, "kg/m**3"),
        "heat_capacity": q(CP, "J/(kg*K)"),
        "initial_temperature": q(T0, "degC"),
        "inner": Boundary(kind="symmetry"),
        "outer": Boundary(kind="convection", h=q(H, "W/(m**2*K)"), ambient=q(T_INF, "degC")),
        "cells": 40,
    } | model
    study = Study(horizon=q(horizon, "s"), rtol=1e-9, atol=1e-9, n_points=11)
    return ModelSpec(model=Heat1D.model_validate(fields), study=study)


def _roots(f: Any, n: int, upper: float) -> list[float]:
    """Les ``n`` premières racines positives de ``f`` (changements de signe sur une grille fine)."""
    x = np.linspace(1e-9, upper, 200_000)
    y = f(x)
    idx = np.nonzero(np.sign(y[:-1]) != np.sign(y[1:]))[0]
    return [float(brentq(f, x[i], x[i + 1])) for i in idx[:n]]


def sphere_centre(t: float) -> float:
    lams = _roots(lambda x: (1 - BI) * np.sin(x) - x * np.cos(x), 60, 200.0)
    theta = sum(
        4
        * (np.sin(lam) - lam * np.cos(lam))
        / (2 * lam - np.sin(2 * lam))
        * np.exp(-(lam**2) * ALPHA * t / R**2)
        for lam in lams
    )
    return T_INF + (T0 - T_INF) * theta


def cylinder_centre(t: float) -> float:
    lams = _roots(lambda x: x * j1(x) - BI * j0(x), 60, 200.0)
    theta = sum(
        2 * j1(lam) / (lam * (j0(lam) ** 2 + j1(lam) ** 2)) * np.exp(-(lam**2) * ALPHA * t / R**2)
        for lam in lams
    )
    return T_INF + (T0 - T_INF) * theta


def field(r: RunResult) -> np.ndarray[Any, np.dtype[np.float64]]:
    assert r.field_tx is not None and r.position_m is not None
    return np.asarray(r.field_tx, dtype=np.float64)


def centre(r: RunResult) -> np.ndarray:
    return field(r)[:, 0] - 273.15


@pytest.mark.parametrize(
    ("geometry", "exact"), [("sphere", sphere_centre), ("cylinder", cylinder_centre)]
)
def test_centre_temperature_matches_the_eigenfunction_series(geometry: str, exact: Any) -> None:
    r = simulate_heat1d(spec(geometry))
    assert r.status == "converged"
    for t, got in zip(r.time_s[2:], centre(r)[2:], strict=True):  # Fo > 0,02 : série convergée
        assert got == pytest.approx(exact(t), abs=0.05)


def test_slab_between_two_plates_matches_fourier_series() -> None:
    plate = Boundary(kind="temperature", temperature=q(20.0, "degC"))
    s = spec("slab", inner=plate, outer=plate, size=q(2.0, "mm"), cells=40)
    r = simulate_heat1d(s)
    length = 2e-3
    x = np.asarray(r.position_m)
    fo = ALPHA * r.time_s[5] / length**2
    exact = 20.0 + (T0 - 20.0) * sum(
        4 / (n * np.pi) * np.sin(n * np.pi * x / length) * np.exp(-((n * np.pi) ** 2) * fo)
        for n in range(1, 400, 2)
    )
    np.testing.assert_allclose(field(r)[5] - 273.15, exact, atol=1e-3 * (T0 - 20.0))


def test_imposed_flux_conserves_energy_exactly() -> None:
    """Volumes finis : l'énergie entrée par le flux est toute dans la plaque, sans erreur."""
    s = spec(
        "slab",
        inner=Boundary(kind="flux", flux=q(2e4, "W/m**2")),
        outer=Boundary(kind="symmetry"),
        cells=17,
    )
    r = simulate_heat1d(s)
    mean = field(r)[:, 1:-1].mean(axis=1)  # mailles de même volume
    expected = (T0 + 273.15) + 2e4 * r.time_s / (RHO * CP * R)
    np.testing.assert_allclose(mean, expected, rtol=1e-7)


def test_temperature_dependent_conductivity_reaches_the_kirchhoff_profile() -> None:
    """Régime permanent : ∫k dT varie linéairement en x (transformation de Kirchhoff)."""
    k = TemperatureDependent(
        expression="k0 * (1 + b * (T - T_ref))",
        unit="W/(m*K)",
        parameters={
            "k0": q(0.4, "W/(m*K)"),
            "b": q(4.0, "1/kK"),  # 4e-3 1/K, saisi dans une autre unité
            "T_ref": q(26.85, "degC"),  # 300 K
        },
        source=Source.USER,
    )
    hot = Boundary(kind="temperature", temperature=q(500.0, "K"))
    cold = Boundary(kind="temperature", temperature=q(300.0, "K"))
    s = spec("slab", conductivity=k, inner=hot, outer=cold, horizon=200.0, cells=50)
    r = simulate_heat1d(s)

    def kirchhoff(temp: np.ndarray) -> np.ndarray:
        u = temp - 300.0
        return 0.4 * (u + 2e-3 * u**2)  # type: ignore[no-any-return]

    x, temp = np.asarray(r.position_m), field(r)[-1]
    expected = kirchhoff(np.array(500.0)) * (1 - x / 1.5e-3)
    np.testing.assert_allclose(kirchhoff(temp), expected, atol=2e-3 * kirchhoff(np.array(500.0)))


def test_threshold_time_matches_the_analytical_crossing() -> None:
    """Démonstrateur D1 : temps pour que le cœur du granulé passe sous 60 °C."""
    s = spec(threshold=Threshold(position=q(0.0, "m"), temperature=q(60.0, "degC")), horizon=40.0)
    exact = brentq(lambda t: sphere_centre(t) - 60.0, 0.5, 40.0)
    assert simulate_heat1d(s).outputs["t_threshold"] == pytest.approx(exact, rel=2e-3)


def test_threshold_never_reached_is_nan_not_an_error() -> None:
    s = spec(threshold=Threshold(position=q(0.0, "m"), temperature=q(10.0, "degC")))
    r = simulate_heat1d(s)
    assert r.status == "converged" and np.isnan(r.outputs["t_threshold"])


def test_observed_order_of_convergence_is_two() -> None:
    report = convergence_study(spec(cells=10, horizon=3.0))
    assert report.verified, report
    assert report.error_estimate < 0.05


def test_runs_through_the_model_spec_and_stays_exploratory() -> None:
    s = spec()
    assert ModelSpec.model_validate_json(s.model_dump_json()) == s
    assert simulate_spec(s).fingerprint == simulate_heat1d(s).fingerprint
    a = assess(s)
    assert a.level == "exploratory"
    assert "model.conductivity : valeur illustrative" in a.reasons


@pytest.mark.parametrize(
    "model",
    [
        {"geometry": "cylinder", "inner": Boundary(kind="flux", flux=q(1.0, "W/m**2"))},
        {"outer": {"kind": "convection", "h": q(10.0, "W/(m**2*K)")}},  # milieu manquant
        {"conductivity": {"expression": "T.__class__", "unit": "W/(m*K)", "source": "user"}},
        {"conductivity": {"expression": "T", "unit": "W/(m*K)", "source": "user"}},  # dimension
    ],
)
def test_ill_posed_models_are_refused_by_the_schema(model: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        spec(**model)


def test_inconsistent_values_are_all_reported_before_computing() -> None:
    s = spec(size=q(1.5, "kg"), probes=(q(1.0, "m"),))
    with pytest.raises(ParameterError) as e:
        simulate_heat1d(s)
    assert any("size" in p for p in e.value.problems)
