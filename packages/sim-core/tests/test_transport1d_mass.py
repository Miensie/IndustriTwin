"""Diffusion de matière 1D : vérification contre les références du cours (§6, §7, §11)."""

from typing import Any

import numpy as np
import pytest
from pydantic import ValidationError
from sim_core.contract import RunResult
from sim_core.solver import ParameterError
from sim_core.spec import (
    Diffusion1D,
    Law,
    Layer,
    MassBoundary,
    ModelSpec,
    Quantity,
    Source,
    Study,
    Threshold,
    assess,
)
from sim_core.transport1d import convergence_study, simulate_1d

# Valeurs de test (ordres de grandeur du cours), pas des données réelles.
L, D, C0 = 100e-6, 1e-12, 50.0  # film de 100 µm, m²/s, mol/m³
TAU = L**2 / D  # 10 000 s


def q(value: float, unit: str) -> Quantity:
    return Quantity(value=value, unit=unit, source=Source.ILLUSTRATIVE)


SYMMETRY = MassBoundary(kind="symmetry")


def sink(c: float = 0.0) -> MassBoundary:
    return MassBoundary(kind="concentration", concentration=q(c, "mol/m**3"))


def layer(thickness: float = L, d: Any = None, s: float | None = None, c0: float = C0) -> Layer:
    return Layer(
        thickness=q(thickness * 1e6, "um"),
        diffusivity=d if d is not None else q(D, "m**2/s"),
        solubility=None if s is None else q(s, "dimensionless"),
        initial=q(c0, "mol/m**3"),
    )


def spec(horizon: float = 0.5 * TAU, n_points: int = 51, **model: Any) -> ModelSpec:
    fields = {
        "species": "additif",
        "unit": "mol/m**3",
        "geometry": "slab",
        "temperature": q(40.0, "degC"),
        "layers": (layer(),),
        "inner": SYMMETRY,
        "outer": sink(),
        "cells": 40,
    } | model
    study = Study(horizon=q(horizon, "s"), rtol=1e-9, atol=1e-12, n_points=n_points)
    return ModelSpec(model=Diffusion1D.model_validate(fields), study=study)


def series(r: RunResult, name: str) -> np.ndarray[Any, np.dtype[np.float64]]:
    return np.asarray(r.series[name], dtype=np.float64)


def test_migration_to_a_perfect_sink_matches_crank() -> None:
    """§6.2.1 : film dont une face est au contact d'un puits parfait, l'autre imperméable."""
    r = simulate_1d(spec())
    t = r.time_s
    exact = C0 * np.asarray(
        sum(
            8
            / ((2 * n + 1) ** 2 * np.pi**2)
            * np.exp(-((2 * n + 1) ** 2) * np.pi**2 * t / (4 * TAU))
            for n in range(200)
        )
    )
    np.testing.assert_allclose(series(r, "C moyen")[1:], exact[1:], rtol=2e-3)


def test_migration_into_a_liquid_conserves_mass_and_reaches_partition_equilibrium() -> None:
    """Démonstrateur D2 (§6.2) : film au contact d'un liquide bien mélangé, partage K."""
    depth, k = 2e-3, 0.5  # V/A = 2 mm de liquide ; K = C(film) / C(liquide)
    liquid = MassBoundary(
        kind="reservoir",
        depth=q(depth * 1e3, "mm"),
        partition=q(k, "dimensionless"),
        initial=q(0.0, "mol/m**3"),
    )
    r = simulate_1d(spec(horizon=10 * TAU, outer=liquid))
    film, milieu = series(r, "C moyen"), series(r, "C du milieu (extérieur)")
    np.testing.assert_allclose(L * film + depth * milieu, L * C0, rtol=1e-8)  # bilan exact
    assert milieu[-1] == pytest.approx(L * C0 / (L * k + depth), rel=1e-4)
    assert series(r, f"C(x={L:g} m)")[-1] == pytest.approx(k * milieu[-1], rel=1e-6)


def test_permeation_lag_time_is_l2_over_6d() -> None:
    """§6.5 : la quantité cumulée traversant la membrane tend vers une droite coupant t en θ."""
    membrane = spec(
        horizon=2 * TAU,
        n_points=401,
        layers=(layer(c0=0.0),),
        inner=sink(C0),
        outer=sink(0.0),
    )
    r = simulate_1d(membrane)
    out = -series(r, f"flux entrant (x={L:g} m)")
    cumulative = np.concatenate(([0.0], np.cumsum(np.diff(r.time_s) * (out[1:] + out[:-1]) / 2)))
    late = r.time_s > 1.2 * TAU
    slope, intercept = np.polyfit(r.time_s[late], cumulative[late], 1)
    assert -intercept / slope == pytest.approx(TAU / 6, rel=1e-2)
    assert slope == pytest.approx(D * C0 / L, rel=1e-3)


def test_multilayer_steady_flux_is_the_series_of_resistances() -> None:
    """Exercice 4 : PE / EVOH / PE ; le flux permanent est Δa / Σ Lᵢ/(Dᵢ Sᵢ)."""
    layers = (
        layer(40e-6, q(1e-12, "m**2/s"), 1.0, 0.0),
        layer(10e-6, q(1e-14, "m**2/s"), 3.0, 0.0),
        layer(40e-6, q(1e-12, "m**2/s"), 1.0, 0.0),
    )
    r = simulate_1d(spec(horizon=20 * TAU, layers=layers, inner=sink(C0), outer=sink(0.0)))
    resistance = 40e-6 / 1e-12 + 10e-6 / (1e-14 * 3.0) + 40e-6 / 1e-12
    assert series(r, "flux entrant (x=0)")[-1] == pytest.approx(C0 / resistance, rel=2e-3)
    assert -series(r, f"flux entrant (x={90e-6:g} m)")[-1] == pytest.approx(
        C0 / resistance, rel=2e-3
    )


def test_closed_bilayer_reaches_equal_activity() -> None:
    """Équilibre de partage : C₂ / C₁ = S₂ / S₁, masse conservée (§6.5)."""
    layers = (layer(50e-6, s=1.0, c0=C0), layer(50e-6, s=4.0, c0=0.0))
    r = simulate_1d(spec(horizon=10 * TAU, layers=layers, outer=SYMMETRY))
    activity = C0 * 50e-6 / (1.0 * 50e-6 + 4.0 * 50e-6)
    assert series(r, "C(x=0 m)")[-1] == pytest.approx(activity, rel=1e-4)
    assert series(r, f"C(x={100e-6:g} m)")[-1] == pytest.approx(4.0 * activity, rel=1e-4)


def test_first_order_consumption_gives_the_thiele_cosh_profile() -> None:
    """§7.2 : régime permanent C(x)/Cs = cosh(φ x/L) / cosh(φ), φ = L √(k/D)."""
    k = 9.0 * D / L**2  # module de Thiele φ = 3
    reaction = Law(
        expression="-k * C", unit="mol/m**3/s", parameters={"k": q(k, "1/s")}, source=Source.USER
    )
    s = spec(horizon=5 * TAU, layers=(layer(c0=0.0),), outer=sink(C0), reaction=reaction)
    r = simulate_1d(s)
    assert r.field_tx is not None and r.position_m is not None
    exact = C0 * np.cosh(3.0 * r.position_m / L) / np.cosh(3.0)
    np.testing.assert_allclose(r.field_tx[-1], exact, atol=2e-3 * C0)


ARRHENIUS = Law(
    expression="A * exp(-Ea / (R * T))",
    unit="1/s",
    parameters={"A": q(1e7, "1/s"), "Ea": q(80.0, "kJ/mol")},
    source=Source.USER,
)


def test_antioxidant_consumption_only_and_lifetime_threshold() -> None:
    """§11.3 : sans perte en surface, C moyen = C₀ e^(-kt) ; temps pour atteindre 10 % de C₀."""
    k = 1e7 * np.exp(-80e3 / (8.314462618 * 333.15))
    reaction = Law(
        expression="-k_T * C",
        unit="mol/m**3/s",
        parameters={"k_T": q(k, "1/s")},
        source=Source.USER,
    )
    s = spec(
        horizon=3.0 / k,
        temperature=q(60.0, "degC"),
        outer=SYMMETRY,
        reaction=reaction,
        threshold=Threshold(value=q(0.1 * C0, "mol/m**3")),
    )
    r = simulate_1d(s)
    np.testing.assert_allclose(series(r, "C moyen"), C0 * np.exp(-k * r.time_s), rtol=1e-6)
    assert r.outputs["t_threshold"] == pytest.approx(np.log(10.0) / k, rel=1e-5)


def test_surface_loss_only_with_fast_diffusion_is_exponential() -> None:
    """§11.3 : plaque d'épaisseur e, perte H aux deux faces, diffusion rapide : e^(-2Ht/e)."""
    h, e = 1e-11, 2 * L  # nombre de Biot massique H (e/2) / D = 5e-4 : diffusion rapide
    loss = MassBoundary(kind="convection", h=q(h, "m/s"), ambient=q(0.0, "mol/m**3"))
    r = simulate_1d(spec(horizon=e / h, outer=loss))
    np.testing.assert_allclose(series(r, "C moyen"), C0 * np.exp(-2 * h * r.time_s / e), rtol=1e-3)


def test_arrhenius_law_in_t_equals_the_constant_it_evaluates_to() -> None:
    d_law = Law(
        expression="D0 * exp(-Ea / (R * T))",
        unit="m**2/s",
        parameters={"D0": q(1e-4, "m**2/s"), "Ea": q(50.0, "kJ/mol")},
        source=Source.USER,
    )
    d_value = 1e-4 * np.exp(-50e3 / (8.314462618 * 313.15))
    by_law = simulate_1d(spec(layers=(layer(d=d_law),)))
    by_value = simulate_1d(spec(layers=(layer(d=q(d_value, "m**2/s")),)))
    np.testing.assert_allclose(series(by_law, "C moyen"), series(by_value, "C moyen"), rtol=1e-7)


def test_concentration_dependent_diffusivity_is_used() -> None:
    """§6.4 : D(C) croissant accélère la désorption par rapport à D constant = D(0)."""
    d_of_c = Law(
        expression="D0 * exp(b * C)",
        unit="m**2/s",
        parameters={"D0": q(D, "m**2/s"), "b": q(0.02, "m**3/mol")},
        source=Source.USER,
    )
    faster = simulate_1d(spec(layers=(layer(d=d_of_c),)))
    constant = simulate_1d(spec())
    assert series(faster, "C moyen")[-1] < 0.9 * series(constant, "C moyen")[-1]


def test_observed_order_of_convergence_is_two() -> None:
    report = convergence_study(spec(cells=10, horizon=0.2 * TAU))
    assert report.verified, report


def test_confidence_lists_every_illustrative_value_of_the_model() -> None:
    reasons = assess(spec()).reasons
    assert "model.layers.0.diffusivity : valeur illustrative" in reasons
    assert "model.temperature : valeur illustrative" in reasons


@pytest.mark.parametrize(
    "model",
    [
        {"outer": {"kind": "reservoir", "depth": q(1.0, "mm"), "initial": q(0.0, "mol/m**3")}},
        {"reaction": {"expression": "-k * X", "unit": "mol/m**3/s", "source": "user"}},
        {"reaction": {"expression": "-C", "unit": "mol/m**3/s", "source": "user"}},  # dimension
        {"geometry": "sphere", "inner": {"kind": "flux", "flux": q(1.0, "mol/m**2/s")}},
        {"unit": "pas_une_unite"},
    ],
)
def test_ill_posed_models_are_refused_by_the_schema(model: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        spec(**model)


def test_inconsistent_units_are_all_reported_before_computing() -> None:
    bad = Layer(thickness=q(1.0, "kg"), diffusivity=q(D, "m/s"), initial=q(C0, "mol/m**3"))
    with pytest.raises(ParameterError) as e:
        simulate_1d(spec(layers=(bad,)))
    assert len(e.value.problems) >= 2
