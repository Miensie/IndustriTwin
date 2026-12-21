"""ModelSpec v1 : les modèles de la bibliothèque tournent depuis une spécification."""

import numpy as np
import pytest
from pydantic import ValidationError
from sim_core.models import CSTR, LIBRARY
from sim_core.solver import ParameterError, simulate
from sim_core.spec import (
    Assumption,
    Confidence,
    ModelSpec,
    Quantity,
    Source,
    assess,
    from_library,
    simulate_spec,
)


@pytest.mark.parametrize("model_id", sorted(LIBRARY))
def test_library_model_runs_from_its_spec(model_id: str) -> None:
    model = LIBRARY[model_id]
    spec = from_library(model)
    assert all(q.source is Source.ILLUSTRATIVE for q in spec.parameters.values())
    direct, via_spec = simulate(model), simulate_spec(spec)
    assert via_spec.status == direct.status == "converged"
    assert via_spec.fingerprint == direct.fingerprint
    for name, series in direct.series.items():
        np.testing.assert_array_equal(via_spec.series[name], series)


def test_spec_survives_a_json_round_trip() -> None:
    spec = from_library(CSTR)
    assert ModelSpec.model_validate_json(spec.model_dump_json()) == spec


def test_units_are_converted_to_the_model_si_units() -> None:
    spec = from_library(CSTR)
    litres = spec.model_copy(
        update={
            "parameters": spec.parameters
            | {"V": Quantity(value=1000.0, unit="L", source=Source.USER)},
        }
    )
    hours = spec.model_copy(
        update={"study": spec.study.model_copy(update={"horizon": _q(2.0, "h")})}
    )
    np.testing.assert_allclose(simulate_spec(litres).series["C_A"], simulate(CSTR).series["C_A"])
    assert simulate_spec(hours).time_s[-1] == pytest.approx(7200.0)


def test_every_problem_is_reported_before_any_computation() -> None:
    spec = from_library(CSTR)
    bad = spec.model_copy(
        update={
            "parameters": spec.parameters | {"V": _q(1.0, "kg"), "nope": _q(1.0, "m")},
            "study": spec.study.model_copy(update={"horizon": _q(1.0, "m")}),
        }
    )
    with pytest.raises(ParameterError) as e:
        simulate_spec(bad)
    assert len(e.value.problems) == 3


def test_unknown_model_or_version_is_refused() -> None:
    spec = from_library(CSTR)
    other = spec.model.model_copy(update={"model_version": "0.0.0"})
    with pytest.raises(ParameterError, match="indisponible"):
        simulate_spec(spec.model_copy(update={"model": other}))


@pytest.mark.parametrize(
    "fields",
    [
        {"value": 1.0, "unit": "m", "source": "assumption"},  # hypothèse sans justification
        {"value": 1.0, "unit": "m", "source": "material_db", "reference": " "},
        {"value": float("nan"), "unit": "m", "source": "user"},
        {"value": 1.0, "unit": "furlongs_per_fortnite", "source": "user"},
        {"value": 1.0, "unit": "m", "source": "memory_of_the_llm"},
    ],
)
def test_a_value_without_valid_unit_or_source_is_refused(fields: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Quantity.model_validate(fields)


def test_confidence_is_exploratory_until_every_value_is_sourced() -> None:
    spec = from_library(CSTR)
    assert assess(spec).level is Confidence.EXPLORATORY
    assert len(assess(spec).reasons) == len(spec.parameters) + len(spec.initial_state)
    sourced = spec.model_copy(
        update={
            "parameters": {n: _q(q.value, q.unit) for n, q in spec.parameters.items()},
            "initial_state": {n: _q(q.value, q.unit) for n, q in spec.initial_state.items()},
        }
    )
    assert assess(sourced).level is Confidence.UNVERIFIED and assess(sourced).reasons == ()
    pending = sourced.model_copy(update={"assumptions": (Assumption(text="mélange parfait"),)})
    assert assess(pending).level is Confidence.EXPLORATORY
    validated = sourced.model_copy(
        update={"assumptions": (Assumption(text="mélange parfait", status="validated"),)}
    )
    assert assess(validated).level is Confidence.UNVERIFIED


def _q(value: float, unit: str) -> Quantity:
    return Quantity(value=value, unit=unit, source=Source.USER)
