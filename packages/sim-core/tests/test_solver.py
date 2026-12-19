"""Garde-fous du solveur : validation des entrées, traçabilité, bibliothèque."""

import math

import pytest
from sim_core.contract import UNITS
from sim_core.models import CSTR, HEATED_TANK, LIBRARY
from sim_core.solver import MAX_POINTS, ParameterError, SolverSettings, simulate, validate


@pytest.mark.parametrize(
    ("parameters", "settings"),
    [
        ({"m": -1.0}, None),
        ({"m": math.nan}, None),
        ({"m": math.inf}, None),
        ({"inconnu": 1.0}, None),
        ({}, SolverSettings(horizon_s=0.0)),
        ({}, SolverSettings(horizon_s=math.inf)),
        ({}, SolverSettings(method="eval")),
        ({}, SolverSettings(rtol=0.5)),
        ({}, SolverSettings(n_points=MAX_POINTS + 1)),
    ],
)
def test_invalid_inputs_are_rejected_before_any_computation(
    parameters: dict[str, float], settings: SolverSettings | None
) -> None:
    with pytest.raises(ParameterError):
        simulate(HEATED_TANK, parameters, settings=settings)


def test_all_problems_are_reported_together() -> None:
    with pytest.raises(ParameterError) as error:
        simulate(HEATED_TANK, {"m": -1.0, "cp": -1.0})
    assert len(error.value.problems) == 2


def test_fingerprint_is_reproducible_and_input_sensitive() -> None:
    a = simulate(CSTR)
    assert a.fingerprint == simulate(CSTR).fingerprint
    assert a.fingerprint != simulate(CSTR, {"T": 331.0}).fingerprint


def test_result_carries_traceability() -> None:
    result = simulate(CSTR)
    assert result.model_version == CSTR.version
    assert result.units == {"C_A": "mol/m**3", "C_B": "mol/m**3"}
    assert result.stats.steps > 0
    assert len(result.time_s) == 501


def test_library_models_declare_si_units_and_documentation() -> None:
    for model in LIBRARY.values():
        assert model.equations and model.assumptions and model.limits and model.references
        for v in (*model.parameters, *model.states):
            # unité cohérente avec le SI : conversion vers base SI de facteur 1
            q = UNITS.Quantity(1.0, v.unit)
            assert math.isclose(q.to_base_units().magnitude, 1.0), (model.id, v.name)


def test_validate_fills_defaults_without_computing() -> None:
    inputs = validate(CSTR, {"T": 340.0})
    assert inputs.parameters["T"] == 340.0
    assert inputs.parameters["V"] == 1.0  # valeur par défaut
    assert inputs.horizon_s == CSTR.default_horizon_s
    assert inputs.method == CSTR.default_method
