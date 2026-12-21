"""Spécification de modèle (ModelSpec), schéma v1 (docs/v2-simulation/03 §1, ADR 0003).

Objet unique que l'interface, le copilote IA et les moteurs lisent et écrivent. Toute valeur
numérique porte son unité et sa source : aucune valeur n'entre dans un calcul sans dire d'où elle
vient. La v1 ne référence que les modèles de la bibliothèque ; les physiques composables (moteur
1D, éléments finis) s'ajouteront comme d'autres variantes du champ ``model``.
"""

import math
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal, Self

import pint
from pydantic import BaseModel, ConfigDict, Field, model_validator

from sim_core.contract import UNITS, Method, Model, RunResult, Variable
from sim_core.models import LIBRARY
from sim_core.solver import ParameterError, SolverSettings, simulate


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Source(StrEnum):
    USER = "user"  # donnée par l'utilisateur
    MATERIAL_DB = "material_db"  # fiche de la base de matériaux (référence : id@version)
    DATASET = "dataset"  # identifiée sur des mesures importées (référence : id du jeu)
    ASSUMPTION = "assumption"  # hypothèse assumée (référence : justification)
    ILLUSTRATIVE = "illustrative"  # valeur de démonstration, jamais une donnée réelle


_NEEDS_REFERENCE = {Source.MATERIAL_DB, Source.DATASET, Source.ASSUMPTION}


class Quantity(_Strict):
    value: float
    unit: str = Field(min_length=1, max_length=64)  # format pint, ex. "m**3/s", "degC"
    source: Source
    reference: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def _check(self) -> Self:
        if not math.isfinite(self.value):
            raise ValueError("valeur non finie")
        try:
            UNITS.Unit(self.unit)
        except (pint.errors.UndefinedUnitError, ValueError, AssertionError) as e:
            raise ValueError(f"unité inconnue : « {self.unit} »") from e
        if self.source in _NEEDS_REFERENCE and not self.reference.strip():
            raise ValueError(f"une valeur de source « {self.source} » doit citer sa référence")
        return self


class Assumption(_Strict):
    text: str = Field(min_length=1, max_length=1000)
    status: Literal["proposed", "validated", "rejected"] = "proposed"
    rationale: str = Field(default="", max_length=2000)


class Problem(_Strict):
    objective: str = Field(default="", max_length=2000)
    targets: tuple[str, ...] = ()  # grandeurs recherchées, ex. "temps pour que T cœur < 80 °C"


class LibraryModelRef(_Strict):
    kind: Literal["library"] = "library"
    model_id: str = Field(min_length=1, max_length=80)
    model_version: str = Field(min_length=1, max_length=20)


class Study(_Strict):
    horizon: Quantity | None = None  # None : horizon par défaut du modèle (dynamique)
    method: Method | None = None
    rtol: float = Field(default=1e-6, ge=1e-12, le=1e-2)
    atol: float = Field(default=1e-9, gt=0, le=1)
    n_points: int = Field(default=501, ge=2, le=10_000)


class ModelSpec(_Strict):
    schema_version: Literal[1] = 1
    problem: Problem = Problem()
    assumptions: tuple[Assumption, ...] = ()
    model: LibraryModelRef
    parameters: dict[str, Quantity] = {}
    initial_state: dict[str, Quantity] = {}
    study: Study = Study()


class Confidence(StrEnum):
    """Statut de confiance d'un résultat (docs/v2-simulation/03 §5). Les niveaux « vérifié »,
    « calibré » et « validé » arriveront avec les études de convergence et la calibration."""

    EXPLORATORY = "exploratory"  # au moins une valeur illustrative ou une hypothèse non validée
    UNVERIFIED = "unverified"  # valeurs sourcées, résolution pas encore vérifiée


@dataclass(frozen=True)
class Assessment:
    level: Confidence
    reasons: tuple[str, ...]


def assess(spec: ModelSpec) -> Assessment:
    """Statut calculé à partir de la spécification : jamais déclaré à la main."""
    values = {**spec.parameters, **spec.initial_state}
    reasons = [
        f"{n} : valeur illustrative" for n, q in values.items() if q.source is Source.ILLUSTRATIVE
    ]
    reasons += [
        f"hypothèse non validée : {a.text}" for a in spec.assumptions if a.status == "proposed"
    ]
    return Assessment(Confidence.EXPLORATORY if reasons else Confidence.UNVERIFIED, tuple(reasons))


def from_library(model: Model) -> ModelSpec:
    """Spécification d'un modèle de la bibliothèque, avec ses valeurs par défaut."""

    def q(v: Variable) -> Quantity:
        if v.illustrative_default:
            return Quantity(value=v.default, unit=v.unit, source=Source.ILLUSTRATIVE)
        return Quantity(
            value=v.default,
            unit=v.unit,
            source=Source.ASSUMPTION,
            reference=f"valeur par défaut du modèle {model.id} v{model.version}",
        )

    steady = model.steady is not None
    return ModelSpec(
        model=LibraryModelRef(model_id=model.id, model_version=model.version),
        parameters={v.name: q(v) for v in model.parameters},
        initial_state={} if steady else {v.name: q(v) for v in model.states},
    )


def _to_si(
    given: dict[str, Quantity], variables: tuple[Variable, ...], kind: str, problems: list[str]
) -> dict[str, float]:
    units = {v.name: v.unit for v in variables}
    values: dict[str, float] = {}
    for name, q in given.items():
        if name not in units:
            problems.append(f"{kind} inconnu : « {name} »")
            continue
        try:
            values[name] = float(UNITS.Quantity(q.value, q.unit).to(units[name]).magnitude)
        except pint.errors.DimensionalityError:
            problems.append(f"{name} : unité « {q.unit} » incompatible avec « {units[name]} »")
    return values


def simulate_spec(spec: ModelSpec) -> RunResult:
    """Convertit la spécification en unités SI du modèle, puis la résout.

    Lève ``ParameterError`` avec tous les problèmes trouvés : modèle ou version inconnus,
    grandeur inconnue, unité incompatible, puis les contrôles habituels de ``validate``.
    """
    model = LIBRARY.get(spec.model.model_id)
    if model is None:
        raise ParameterError([f"modèle inconnu : « {spec.model.model_id} »"])
    if model.version != spec.model.model_version:
        wanted = spec.model.model_version
        raise ParameterError(
            [f"{model.id} : version {wanted} indisponible (actuelle {model.version})"]
        )
    problems: list[str] = []
    params = _to_si(spec.parameters, model.parameters, "paramètre", problems)
    y0 = _to_si(spec.initial_state, model.states, "variable d'état", problems)
    horizon: float | None = None
    if (h := spec.study.horizon) is not None:
        try:
            horizon = float(UNITS.Quantity(h.value, h.unit).to("s").magnitude)
        except pint.errors.DimensionalityError:
            problems.append(f"horizon : unité « {h.unit} » n'est pas une durée")
    if problems:
        raise ParameterError(problems)
    s = spec.study
    settings = SolverSettings(
        horizon_s=horizon, method=s.method, rtol=s.rtol, atol=s.atol, n_points=s.n_points
    )
    return simulate(model, params, y0, settings)
