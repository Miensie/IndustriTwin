"""Spécification de modèle (ModelSpec), schéma v1 (docs/v2-simulation/03 §1, ADR 0003).

Objet unique que l'interface, le copilote IA et les moteurs lisent et écrivent. Toute valeur
numérique porte son unité et sa source : aucune valeur n'entre dans un calcul sans dire d'où elle
vient. La v1 ne référence que les modèles de la bibliothèque ; les physiques composables (moteur
1D, éléments finis) s'ajouteront comme d'autres variantes du champ ``model``.
"""

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Annotated, Literal, Self

import pint
from pydantic import BaseModel, ConfigDict, Field, model_validator

from sim_core.contract import UNITS, Method, Model, RunResult, Variable
from sim_core.models import LIBRARY
from sim_core.solver import ParameterError, SolverSettings, simulate

if TYPE_CHECKING:
    from sim_core.expressions import Expression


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

    def for_expression(self) -> tuple[float, str]:
        """(valeur, unité) utilisables dans une expression : une température en °C ou °F est
        une température absolue, convertie en K (les formules ne connaissent que K)."""
        q = UNITS.Quantity(self.value, self.unit)
        try:
            _ = q * q
        except pint.errors.OffsetUnitCalculusError:
            return float(q.to("K").magnitude), "K"
        return self.value, self.unit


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


class Law(_Strict):
    """Loi d'une grandeur, ex. ``k0 * (1 + b * (T - T_ref))`` ou ``D0 * exp(-Ea / (R * T))``.

    Les variables d'état utilisables (T, C…) dépendent du modèle qui contient la loi, qui la
    vérifie. Les nombres d'une expression sont sans dimension : un coefficient dimensionné
    (b en 1/K) est un paramètre nommé, avec son unité et sa source.
    """

    expression: str = Field(min_length=1, max_length=500)
    unit: str = Field(min_length=1, max_length=64)
    parameters: dict[str, Quantity] = Field(default={}, max_length=20)
    source: Source  # source de la loi elle-même
    reference: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.source in _NEEDS_REFERENCE and not self.reference.strip():
            raise ValueError(f"une valeur de source « {self.source} » doit citer sa référence")
        return self

    def compile(self, state: dict[str, str]) -> Expression:
        """Expression vérifiée avec les variables d'état ``state`` (nom → unité)."""
        from sim_core.expressions import parse_expression

        clash = set(state) & set(self.parameters)
        if clash:
            raise ValueError(f"nom réservé à une variable d'état : {', '.join(sorted(clash))}")
        variables = state | {n: p.for_expression()[1] for n, p in self.parameters.items()}
        return parse_expression(self.expression, self.unit, variables)


def _check_laws(owner: BaseModel, state: dict[str, str]) -> None:
    """Vérifie toutes les lois d'un modèle avec ses variables d'état ; message en clair."""
    from sim_core.expressions import ExpressionError

    for name, value in ((n, getattr(owner, n)) for n in type(owner).model_fields):
        laws = [value] if isinstance(value, Law) else []
        if isinstance(value, tuple):
            laws = [
                x
                for item in value
                if isinstance(item, BaseModel)
                for x in (getattr(item, n) for n in type(item).model_fields)
                if isinstance(x, Law)
            ]
        for law in laws:
            try:
                law.compile(state)
            except (ExpressionError, ValueError) as e:
                raise ValueError(f"{name} : {e}") from e


Property = Quantity | Law


class Boundary(_Strict):
    """Condition à une frontière. ``flux`` est compté positif quand la chaleur entre."""

    kind: Literal["temperature", "flux", "convection", "symmetry"]
    temperature: Quantity | None = None  # « temperature »
    flux: Quantity | None = None  # « flux », W/m²
    h: Quantity | None = None  # « convection », W/(m²·K)
    ambient: Quantity | None = None  # « convection », température du milieu

    @model_validator(mode="after")
    def _check(self) -> Self:
        needed = {
            "temperature": ("temperature",),
            "flux": ("flux",),
            "convection": ("h", "ambient"),
            "symmetry": (),
        }[self.kind]
        given = {n for n in ("temperature", "flux", "h", "ambient") if getattr(self, n) is not None}
        if given != set(needed):
            raise ValueError(
                f"une condition « {self.kind} » attend exactement : {needed or 'rien'}"
            )
        return self


class Threshold(_Strict):
    """Événement « temps pour que la grandeur franchisse ``value`` » en ``position``, ou en
    moyenne sur le volume si ``position`` est absente (ex. teneur moyenne en antioxydant)."""

    position: Quantity | None = None
    value: Quantity


class Heat1D(_Strict):
    """Conduction transitoire 1D : rho cp dT/dt = (1/r^m) d/dr (r^m k dT/dr), m = 0, 1, 2."""

    kind: Literal["heat1d"] = "heat1d"
    geometry: Literal["slab", "cylinder", "sphere"]
    size: Quantity  # épaisseur (plaque) ou rayon
    conductivity: Property
    density: Property
    heat_capacity: Property
    initial_temperature: Quantity
    inner: Boundary  # x = 0 (plaque) ou centre (symétrie imposée pour cylindre et sphère)
    outer: Boundary  # x = L ou r = R
    cells: int = Field(default=50, ge=4, le=5000)
    probes: tuple[Quantity, ...] = ()  # positions suivies dans le temps ; défaut : 0 et L
    threshold: Threshold | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.geometry != "slab" and self.inner.kind != "symmetry":
            raise ValueError(
                "au centre d'un cylindre ou d'une sphère, la condition est la symétrie"
            )
        _check_laws(self, {"T": "K"})
        return self


class MassBoundary(_Strict):
    """Frontière pour une espèce ; concentrations côté matériau, flux compté positif entrant.

    « reservoir » : milieu bien mélangé (liquide au contact d'un film, §6.2) de profondeur
    équivalente ``depth`` = volume / aire de contact ; à l'interface, C(surface) = K · C(milieu).
    """

    kind: Literal["concentration", "flux", "convection", "symmetry", "reservoir"]
    concentration: Quantity | None = None  # « concentration »
    flux: Quantity | None = None  # « flux », (unité de C)·m/s
    h: Quantity | None = None  # « convection » (perte en surface, §11), m/s
    ambient: Quantity | None = None  # « convection », concentration équivalente du milieu
    depth: Quantity | None = None  # « reservoir », m
    partition: Quantity | None = None  # « reservoir », K sans dimension
    initial: Quantity | None = None  # « reservoir », concentration initiale du milieu

    @model_validator(mode="after")
    def _check(self) -> Self:
        needed = {
            "concentration": ("concentration",),
            "flux": ("flux",),
            "convection": ("h", "ambient"),
            "symmetry": (),
            "reservoir": ("depth", "partition", "initial"),
        }[self.kind]
        fields = ("concentration", "flux", "h", "ambient", "depth", "partition", "initial")
        given = {n for n in fields if getattr(self, n) is not None}
        if given != set(needed):
            raise ValueError(
                f"une condition « {self.kind} » attend exactement : {needed or 'rien'}"
            )
        return self


class Layer(_Strict):
    """Couche d'un multicouche. ``solubility`` relative : à l'équilibre entre deux couches,
    C2 / C1 = S2 / S1 (coefficient de partage, §6.5). Une seule couche : laisser vide (1)."""

    thickness: Quantity
    diffusivity: Property  # m²/s, loi possible en T et C
    solubility: Quantity | None = None  # sans dimension, 1 par défaut
    initial: Quantity  # concentration initiale uniforme dans la couche
    cells: int | None = Field(default=None, ge=4, le=5000)


class Diffusion1D(_Strict):
    """Diffusion de Fick 1D isotherme avec réaction : dC/dt = div(D grad C) + r(C, T)."""

    kind: Literal["diffusion1d"] = "diffusion1d"
    species: str = Field(min_length=1, max_length=80)
    unit: str = Field(min_length=1, max_length=64)  # unité de concentration, ex. "mol/m**3"
    geometry: Literal["slab", "cylinder", "sphere"]
    temperature: Quantity  # isotherme ; utilisable comme T dans les lois
    layers: tuple[Layer, ...] = Field(min_length=1, max_length=10)
    reaction: Law | None = None  # vitesse de production, (unité de C)/s ; négative si consommée
    inner: MassBoundary
    outer: MassBoundary
    cells: int = Field(default=60, ge=4, le=5000)  # réparties selon l'épaisseur des couches
    probes: tuple[Quantity, ...] = ()
    threshold: Threshold | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.geometry != "slab" and self.inner.kind != "symmetry":
            raise ValueError(
                "au centre d'un cylindre ou d'une sphère, la condition est la symétrie"
            )
        try:
            UNITS.Unit(self.unit)
        except (pint.errors.UndefinedUnitError, ValueError, AssertionError) as e:
            raise ValueError(f"unité de concentration inconnue : « {self.unit} »") from e
        state = {"C": self.unit, "T": "K"}
        _check_laws(self, state)
        for layer in self.layers:
            _check_laws(layer, state)
        return self


_SPECIES = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
_TERM = re.compile(r"^\s*(\d+(?:\.\d+)?)?\s*([A-Za-z][A-Za-z0-9_]*)\s*$")


def stoichiometry(equation: str) -> dict[str, float]:
    """« A + 2 B -> C » → {A: -1, B: -2, C: +1}. Un côté vide est permis (« -> alpha »)."""
    if equation.count("->") != 1:
        raise ValueError(f"équation sans « -> » unique : « {equation} »")
    nu: dict[str, float] = {}
    for side, sign in zip(equation.split("->"), (-1.0, 1.0), strict=True):
        if not side.strip():
            continue
        for term in side.split("+"):
            match = _TERM.match(term)
            if match is None:
                raise ValueError(f"terme illisible : « {term.strip()} » dans « {equation} »")
            coef, name = match.groups()
            nu[name] = nu.get(name, 0.0) + sign * float(coef or 1.0)
    return {n: v for n, v in nu.items() if v != 0.0}


class Reaction(_Strict):
    """Une réaction : équation stœchiométrique et loi de vitesse r (unité de C par seconde).

    La loi utilise les noms des espèces (dans l'unité du modèle) et T. Chaque espèce varie de
    nu · r, nu étant son coefficient (négatif pour un réactif).
    """

    equation: str = Field(min_length=3, max_length=200)
    rate: Law


class SpeciesThreshold(_Strict):
    """Temps pour que ``species`` franchisse ``value`` (ex. conversion de 90 %)."""

    species: str
    value: Quantity


class Kinetics(_Strict):
    """Réseau de réactions en milieu homogène : dCᵢ/dt = Σⱼ νᵢⱼ rⱼ(C, T) (cours §4).

    ``temperature`` est constante, ou programmée dans le temps par une loi en t (s), ex. une
    rampe de DSC ``T0 + beta * t``.
    """

    kind: Literal["kinetics"] = "kinetics"
    unit: str = Field(min_length=1, max_length=64)  # unité commune des concentrations
    species: dict[str, Quantity] = Field(min_length=1, max_length=50)  # concentrations initiales
    reactions: tuple[Reaction, ...] = Field(min_length=1, max_length=100)
    temperature: Quantity | Law
    threshold: SpeciesThreshold | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        from sim_core.expressions import ExpressionError

        try:
            UNITS.Unit(self.unit)
        except (pint.errors.UndefinedUnitError, ValueError, AssertionError) as e:
            raise ValueError(f"unité de concentration inconnue : « {self.unit} »") from e
        bad = [n for n in self.species if not _SPECIES.match(n) or n in {"T", "t"}]
        if bad:
            raise ValueError(f"nom d'espèce invalide ou réservé (T, t) : {', '.join(bad)}")
        if isinstance(self.temperature, Law):
            try:
                self.temperature.compile({"t": "s"})
            except (ExpressionError, ValueError) as e:
                raise ValueError(f"temperature : {e}") from e
        state = dict.fromkeys(self.species, self.unit) | {"T": "K"}
        for i, r in enumerate(self.reactions):
            unknown = set(stoichiometry(r.equation)) - set(self.species)
            if unknown:
                raise ValueError(
                    f"réaction {i} : espèce non déclarée : {', '.join(sorted(unknown))}"
                )
            try:
                r.rate.compile(state)
            except (ExpressionError, ValueError) as e:
                raise ValueError(f"réaction {i} : {e}") from e
        if self.threshold is not None and self.threshold.species not in self.species:
            raise ValueError(f"seuil sur une espèce non déclarée : « {self.threshold.species} »")
        return self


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
    model: Annotated[LibraryModelRef | Heat1D | Diffusion1D | Kinetics, Field(discriminator="kind")]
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


def _sourced(obj: object, path: str) -> list[tuple[str, Quantity | Law]]:
    """Toutes les valeurs sourcées d'un objet de la spécification, avec leur chemin."""
    if isinstance(obj, Quantity | Law):
        return [(path, obj)]
    items: Iterable[tuple[str, object]]
    if isinstance(obj, BaseModel):
        items = ((n, getattr(obj, n)) for n in type(obj).model_fields)
    elif isinstance(obj, dict):
        items = obj.items()
    elif isinstance(obj, tuple | list):
        items = ((str(i), v) for i, v in enumerate(obj))
    else:
        return []
    return [x for n, v in items for x in _sourced(v, f"{path}.{n}" if path else n)]


def illustrative(spec: BaseModel) -> list[str]:
    """Chemins des valeurs illustratives d'une spécification (ModelSpec, étude éléments finis…)."""
    return [
        f"{n} : valeur illustrative"
        for n, q in _sourced(spec, "")
        if q.source is Source.ILLUSTRATIVE
    ]


def assess(spec: ModelSpec) -> Assessment:
    """Statut calculé à partir de la spécification : jamais déclaré à la main."""
    reasons = illustrative(spec)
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
    if isinstance(spec.model, Heat1D | Diffusion1D):
        from sim_core.transport1d import simulate_1d  # import local : évite un import circulaire

        return simulate_1d(spec)
    if isinstance(spec.model, Kinetics):
        from sim_core.kinetics import simulate_kinetics

        return simulate_kinetics(spec)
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


def _target(data: object, path: str) -> dict[str, object]:
    node = data
    for key in path.split("."):
        try:
            node = node[int(key)] if isinstance(node, list) else node[key]  # type: ignore[index]
        except (KeyError, IndexError, ValueError, TypeError) as e:
            raise ValueError(f"« {path} » : chemin introuvable dans la spec") from e
    if not (isinstance(node, dict) and {"value", "unit", "source"} <= set(node)):
        raise ValueError(f"« {path} » ne désigne pas une grandeur avec unité et source")
    return node


def quantity_at(spec: BaseModel, path: str) -> Quantity:
    """Grandeur au chemin ``path`` (ex. « model.reactions.0.rate.parameters.k »)."""
    return Quantity.model_validate(_target(spec.model_dump(mode="json"), path))


def with_value[S: BaseModel](
    spec: S, path: str, value: float, source: Source = Source.USER, reference: str = ""
) -> S:
    """Copie de ``spec`` où la grandeur au chemin ``path`` (ex. « model.temperature »,
    « model.layers.0.initial ») prend ``value``, dans son unité."""
    data = spec.model_dump(mode="json")
    _target(data, path).update(value=value, source=source.value, reference=reference)
    return type(spec).model_validate(data)


def sweep(spec: ModelSpec, path: str, values: Iterable[float]) -> list[tuple[float, RunResult]]:
    """Balayage paramétrique : un run par valeur de la grandeur ``path``."""
    return [(v, simulate_spec(with_value(spec, path, v))) for v in values]
