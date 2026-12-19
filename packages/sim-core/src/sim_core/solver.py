"""Exécution d'un modèle dynamique avec scipy.integrate.solve_ivp.

Le délai dur et les limites mémoire relèvent du worker (docs/02 §4.4), pas de cette fonction.
"""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import cast

import numpy as np
from scipy.integrate import solve_ivp

from sim_core import __version__
from sim_core.contract import (
    METHODS,
    DomainWarning,
    FloatArray,
    Method,
    Model,
    RunResult,
    SolverStats,
    Variable,
)

MAX_POINTS = 10_000


class ParameterError(ValueError):
    """Entrées refusées avant tout calcul. ``problems`` liste chaque problème en clair."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__(" ; ".join(problems))
        self.problems = problems


@dataclass(frozen=True)
class SolverSettings:
    horizon_s: float | None = None  # None = horizon par défaut du modèle
    method: str | None = None  # None = méthode par défaut du modèle
    rtol: float = 1e-6
    atol: float = 1e-9
    n_points: int = 501


def _resolve(
    variables: tuple[Variable, ...], given: Mapping[str, float], kind: str, problems: list[str]
) -> dict[str, float]:
    known = {v.name for v in variables}
    problems.extend(f"{kind} inconnu : « {name} »" for name in given if name not in known)
    values: dict[str, float] = {}
    for v in variables:
        x = float(given.get(v.name, v.default))
        lo, hi = v.bounds
        if not np.isfinite(x):
            problems.append(f"{v.name} : valeur non finie")
        elif not lo <= x <= hi:
            problems.append(f"{v.name} = {x:g} {v.unit} hors des bornes physiques [{lo:g}, {hi:g}]")
        values[v.name] = x
    return values


def _check_settings(s: SolverSettings, horizon: float, method: str, problems: list[str]) -> None:
    if not (np.isfinite(horizon) and horizon > 0):
        problems.append("l'horizon doit être un nombre fini strictement positif")
    if method not in METHODS:
        problems.append(f"méthode de résolution inconnue : « {method} »")
    if not 1e-12 <= s.rtol <= 1e-2:
        problems.append("rtol doit être compris entre 1e-12 et 1e-2")
    if not 0 < s.atol <= 1:
        problems.append("atol doit être compris entre 0 (exclu) et 1")
    if not 2 <= s.n_points <= MAX_POINTS:
        problems.append(f"n_points doit être compris entre 2 et {MAX_POINTS}")


def _fingerprint(
    model: Model,
    params: Mapping[str, float],
    y0: Mapping[str, float],
    horizon: float,
    method: str,
    s: SolverSettings,
) -> str:
    payload = {
        "model": [model.id, model.version],
        "sim_core": __version__,
        "parameters": params,
        "initial_state": y0,
        "settings": [horizon, method, s.rtol, s.atol, s.n_points],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def _domain_warnings(
    model: Model, params: Mapping[str, float], series: Mapping[str, FloatArray]
) -> list[DomainWarning]:
    warnings = []
    for v in model.parameters:
        lo, hi = v.valid_range or (-np.inf, np.inf)
        if not lo <= params[v.name] <= hi:
            value = f"{v.name} = {params[v.name]:g} {v.unit}"
            msg = f"{value} est hors du domaine validé [{lo:g}, {hi:g}]"
            warnings.append(DomainWarning(v.name, f"{msg} : résultat non garanti."))
    for v in model.states:
        lo, hi = v.valid_range or (-np.inf, np.inf)
        reached = float(series[v.name].min()), float(series[v.name].max())
        if reached[0] < lo or reached[1] > hi:
            msg = (
                f"{v.name} sort du domaine validé [{lo:g}, {hi:g}] {v.unit} "
                f"(atteint [{reached[0]:g}, {reached[1]:g}])"
            )
            warnings.append(DomainWarning(v.name, f"{msg} : résultat non garanti."))
    return warnings


@dataclass(frozen=True)
class ValidatedInputs:
    parameters: dict[str, float]
    initial_state: dict[str, float]
    horizon_s: float
    method: Method


def validate(
    model: Model,
    parameters: Mapping[str, float] | None = None,
    initial_state: Mapping[str, float] | None = None,
    settings: SolverSettings | None = None,
) -> ValidatedInputs:
    """Complète les entrées par les valeurs par défaut et les contrôle, sans calculer.

    Lève ``ParameterError`` avec la liste de tous les problèmes. Sert aussi à l'API pour
    refuser une saisie avant de la mettre en file.
    """
    s = settings or SolverSettings()
    steady = model.steady is not None
    # Un modèle stationnaire n'a ni condition initiale, ni horizon, ni méthode d'intégration.
    horizon = 0.0 if steady else (model.default_horizon_s if s.horizon_s is None else s.horizon_s)
    horizon = float(horizon)
    method = model.default_method if steady else (s.method or model.default_method)
    problems: list[str] = []
    params = _resolve(model.parameters, parameters or {}, "paramètre", problems)
    y0 = _resolve(() if steady else model.states, initial_state or {}, "variable d'état", problems)
    _check_settings(s, 1.0 if steady else horizon, method, problems)
    if problems:
        raise ParameterError(problems)
    return ValidatedInputs(params, y0, horizon, cast(Method, method))


def simulate(
    model: Model,
    parameters: Mapping[str, float] | None = None,
    initial_state: Mapping[str, float] | None = None,
    settings: SolverSettings | None = None,
) -> RunResult:
    """Valide les entrées, intègre le modèle et rend un résultat traçable.

    Lève ``ParameterError`` si une entrée est invalide : aucun calcul n'est alors lancé.
    Un échec du solveur ne lève pas d'exception : il est rendu avec ``status="failed"``.
    """
    s = settings or SolverSettings()
    inputs = validate(model, parameters, initial_state, s)
    params, y0, horizon, method = (
        inputs.parameters,
        inputs.initial_state,
        inputs.horizon_s,
        inputs.method,
    )

    if model.steady is not None:
        return _simulate_steady(model, params, s)
    rhs = model.rhs
    assert rhs is not None  # garanti par Model.__post_init__  # noqa: S101
    sol = solve_ivp(
        lambda t, y: rhs(t, y, params),
        (0.0, horizon),
        np.array(list(y0.values()), dtype=np.float64),
        method=method,
        rtol=s.rtol,
        atol=s.atol,
        dense_output=True,
    )
    dense = sol.sol
    ok = bool(sol.success) and dense is not None
    if dense is not None and ok:
        time = np.linspace(0.0, horizon, s.n_points)
        values = np.asarray(dense(time), dtype=np.float64)
    else:
        time, values = np.asarray(sol.t, dtype=np.float64), np.asarray(sol.y, dtype=np.float64)
    if ok and not np.all(np.isfinite(values)):
        ok, message = False, "Le solveur a produit des valeurs non finies."
    else:
        message = (
            "Intégration terminée."
            if ok
            else f"Le solveur s'est arrêté avant l'horizon : {sol.message}"
        )
    series = {v.name: np.asarray(values[i], dtype=np.float64) for i, v in enumerate(model.states)}

    return RunResult(
        model_id=model.id,
        model_version=model.version,
        sim_core_version=__version__,
        status="converged" if ok else "failed",
        message=message,
        parameters=params,
        initial_state=y0,
        time_s=time,
        series=series,
        units={v.name: v.unit for v in model.states},
        stats=SolverStats(
            method=method,
            rtol=s.rtol,
            atol=s.atol,
            steps=len(sol.t) - 1,
            rhs_evaluations=int(sol.nfev),
            jacobian_evaluations=int(sol.njev),
        ),
        warnings=tuple(_domain_warnings(model, params, series)),
        fingerprint=_fingerprint(model, params, y0, horizon, method, s),
    )


def _simulate_steady(model: Model, params: Mapping[str, float], s: SolverSettings) -> RunResult:
    assert model.steady is not None  # noqa: S101
    sol = model.steady(params, s.n_points)
    series = {v.name: np.asarray(sol.profiles[v.name], dtype=np.float64) for v in model.states}
    finite = all(np.all(np.isfinite(a)) for a in series.values()) and all(
        np.isfinite(x) for x in sol.outputs.values()
    )
    return RunResult(
        model_id=model.id,
        model_version=model.version,
        sim_core_version=__version__,
        status="converged" if finite else "failed",
        message="Solution analytique calculée."
        if finite
        else "Le calcul a produit des valeurs non finies.",
        parameters=params,
        initial_state={},
        time_s=np.empty(0),
        series=series,
        units={v.name: v.unit for v in model.states},
        stats=SolverStats(
            method="solution analytique",
            rtol=s.rtol,
            atol=s.atol,
            steps=0,
            rhs_evaluations=0,
            jacobian_evaluations=0,
        ),
        warnings=tuple(_domain_warnings(model, params, series)),
        fingerprint=_fingerprint(model, params, {}, 0.0, "steady", s),
        position_m=np.asarray(sol.position_m, dtype=np.float64),
        outputs={k: float(v) for k, v in sol.outputs.items()},
    )
