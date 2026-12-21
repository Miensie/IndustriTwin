"""Contrat d'un modèle de la bibliothèque et format des résultats (docs/02 §4.1).

Toutes les grandeurs internes sont en unités SI ; la conversion pour l'affichage se fait aux
frontières (API, interface) avec pint.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Literal, get_args

import numpy as np
import numpy.typing as npt
import pint

FloatArray = npt.NDArray[np.float64]
Rhs = Callable[[float, FloatArray, Mapping[str, float]], FloatArray]


@dataclass(frozen=True)
class SteadyResult:
    """Solution d'un modèle stationnaire : profils le long d'un axe et grandeurs scalaires."""

    position_m: FloatArray
    profiles: Mapping[str, FloatArray]  # une série par variable d'état (profil spatial)
    outputs: Mapping[str, float]  # une valeur par grandeur de sortie


SteadySolver = Callable[[Mapping[str, float], int], SteadyResult]

Method = Literal["RK45", "DOP853", "BDF", "Radau", "LSODA"]
METHODS: tuple[str, ...] = get_args(Method)

UNITS = pint.UnitRegistry()


@dataclass(frozen=True)
class Variable:
    """Grandeur d'un modèle.

    ``bounds`` : limites physiques dures (refus du calcul si dépassées).
    ``valid_range`` : domaine où le modèle a été validé (avertissement si on en sort).
    """

    name: str
    symbol: str  # LaTeX
    unit: str  # unité SI, au format pint
    description: str
    default: float
    bounds: tuple[float, float] = (-np.inf, np.inf)
    valid_range: tuple[float, float] | None = None
    illustrative_default: bool = True  # valeur par défaut de démonstration, pas une donnée réelle


@dataclass(frozen=True, kw_only=True)
class Model:
    """Modèle dynamique (``rhs``, intégré dans le temps) ou stationnaire (``steady``).

    Pour un modèle stationnaire, ``states`` décrit les profils calculés le long de l'axe : leurs
    valeurs par défaut ne servent pas de condition initiale.
    """

    id: str
    version: str
    title: str
    sector: str
    level: Literal["equipment", "process"]
    summary: str
    equations: tuple[str, ...]  # LaTeX
    assumptions: tuple[str, ...]
    limits: tuple[str, ...]
    references: tuple[str, ...]
    parameters: tuple[Variable, ...]
    states: tuple[Variable, ...]  # défaut = condition initiale (modèle dynamique)
    rhs: Rhs | None = None
    default_horizon_s: float = 0.0
    default_method: Method = "LSODA"
    steady: SteadySolver | None = None
    outputs: tuple[Variable, ...] = ()  # grandeurs scalaires calculées (modèle stationnaire)

    @property
    def axis(self) -> Literal["time", "position"]:
        return "time" if self.steady is None else "position"

    def __post_init__(self) -> None:
        if (self.rhs is None) == (self.steady is None):
            raise ValueError(
                f"{self.id} : fournir soit rhs (dynamique), soit steady (stationnaire)"
            )
        if self.steady is None and not self.default_horizon_s > 0:
            raise ValueError(f"{self.id} : horizon par défaut requis pour un modèle dynamique")
        names = [v.name for v in (*self.parameters, *self.states, *self.outputs)]
        if len(names) != len(set(names)):
            raise ValueError(f"{self.id} : noms de variables en double")
        for v in (*self.parameters, *self.states, *self.outputs):
            UNITS.Unit(v.unit)  # lève une erreur si l'unité est inconnue de pint
            lo, hi = v.bounds
            if not lo <= v.default <= hi:
                raise ValueError(f"{self.id}.{v.name} : valeur par défaut hors bornes physiques")


@dataclass(frozen=True)
class DomainWarning:
    variable: str
    message: str


@dataclass(frozen=True)
class SolverStats:
    method: str
    rtol: float
    atol: float
    steps: int
    rhs_evaluations: int
    jacobian_evaluations: int


@dataclass(frozen=True)
class RunResult:
    model_id: str
    model_version: str
    sim_core_version: str
    status: Literal["converged", "failed"]
    message: str
    parameters: Mapping[str, float]
    initial_state: Mapping[str, float]
    time_s: FloatArray  # vide pour un modèle stationnaire
    series: Mapping[str, FloatArray]  # une série par variable d'état, en unité SI
    units: Mapping[str, str]
    stats: SolverStats
    warnings: tuple[DomainWarning, ...] = field(default=())
    fingerprint: str = ""
    position_m: FloatArray | None = None  # axe des profils (stationnaire) ou du champ 1D
    outputs: Mapping[str, float] = field(default_factory=dict)
    field_tx: FloatArray | None = (
        None  # champ T(t, x) d'un modèle 1D : (len(time_s), len(position_m))
    )
