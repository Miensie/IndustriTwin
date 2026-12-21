"""Données mesurées, calage de paramètres et propagation d'incertitudes (docs/v2 §données).

Le format CSV lu est celui qu'exporte l'API : « t [s], C [mol/m**3], ... », séparateur virgule
ou point-virgule (alors avec virgule décimale).
"""

import csv
import io
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
import pint
from scipy.optimize import least_squares
from scipy.stats import t as student

from sim_core.contract import UNITS, FloatArray, RunResult
from sim_core.spec import ModelSpec, Source, quantity_at, simulate_spec, with_value

MAX_ROWS = 100_000
_HEADER = re.compile(r"^\s*(?P<name>[^\[\]]+?)\s*\[(?P<unit>[^\[\]]+)\]\s*$")


@dataclass(frozen=True)
class Observation:
    """Mesures d'une série du modèle (même nom que dans RunResult.series)."""

    series: str
    time_s: FloatArray
    values: FloatArray
    unit: str


def read_csv(text: str) -> list[Observation]:
    """Une observation par colonne après la première (le temps). Cellules vides permises."""
    semicolon = text.splitlines()[0].count(";") > text.splitlines()[0].count(",") if text else False
    rows = list(csv.reader(io.StringIO(text), delimiter=";" if semicolon else ","))
    if len(rows) < 2:
        raise ValueError("le fichier doit contenir un en-tête et au moins une ligne de mesures")
    if len(rows) > MAX_ROWS + 1:
        raise ValueError(f"au plus {MAX_ROWS} lignes de mesures")
    headers = []
    for h in rows[0]:
        m = _HEADER.match(h)
        if not m:
            raise ValueError(f"en-tête « {h} » : attendu « nom [unité] »")
        try:
            UNITS.Unit(m["unit"])
        except (pint.errors.UndefinedUnitError, ValueError, AssertionError) as e:
            raise ValueError(f"en-tête « {h} » : unité inconnue") from e
        headers.append((m["name"], m["unit"]))
    if len(headers) < 2:
        raise ValueError("il faut une colonne de temps et au moins une colonne de mesures")

    def number(cell: str, line: int) -> float:
        cell = cell.strip().replace(",", ".") if semicolon else cell.strip()
        if not cell:
            return math.nan
        try:
            x = float(cell)
        except ValueError as e:
            raise ValueError(f"ligne {line} : « {cell} » n'est pas un nombre") from e
        if not math.isfinite(x):
            raise ValueError(f"ligne {line} : valeur non finie")
        return x

    table = np.array(
        [[number(c, i + 2) for c in row] for i, row in enumerate(rows[1:]) if any(row)]
    )
    if table.ndim != 2 or table.shape[1] != len(headers):
        raise ValueError("toutes les lignes doivent avoir autant de colonnes que l'en-tête")
    try:
        time = UNITS.Quantity(table[:, 0], headers[0][1]).to("s").magnitude
    except pint.errors.DimensionalityError as e:
        raise ValueError("la première colonne doit être un temps") from e
    if np.isnan(time).any() or np.any(np.diff(time) <= 0):
        raise ValueError("les temps doivent être renseignés et strictement croissants")
    observations = []
    for j, (name, unit) in enumerate(headers[1:], start=1):
        keep = ~np.isnan(table[:, j])
        observations.append(Observation(name, time[keep], table[keep, j], unit))
    return observations


def _residuals(result: RunResult, observations: Sequence[Observation]) -> FloatArray:
    parts = []
    for o in observations:
        if o.series not in result.series:
            raise ValueError(f"la série « {o.series} » n'existe pas dans les résultats du modèle")
        try:
            measured = UNITS.Quantity(o.values, o.unit).to(result.units[o.series]).magnitude
        except pint.errors.DimensionalityError as e:
            raise ValueError(
                f"« {o.series} » : unité « {o.unit} » incompatible avec "
                f"« {result.units[o.series]} »"
            ) from e
        if o.time_s.min() < result.time_s[0] or o.time_s.max() > result.time_s[-1]:
            raise ValueError(f"« {o.series} » : mesures hors de l'horizon simulé")
        parts.append(np.interp(o.time_s, result.time_s, result.series[o.series]) - measured)
    return np.concatenate(parts)


def _set(spec: ModelSpec, paths: Sequence[str], x: FloatArray) -> ModelSpec:
    for p, v in zip(paths, x, strict=True):
        spec = with_value(spec, p, float(v))
    return spec


@dataclass(frozen=True)
class Calibration:
    paths: tuple[str, ...]
    units: tuple[str, ...]
    values: FloatArray
    standard_errors: FloatArray  # linéarisation (jacobienne) : sous-estimée si mal identifiable
    confidence_95: FloatArray  # (n, 2), loi de Student à m - n degrés de liberté
    correlation: FloatArray
    rmse: float  # unités des résidus, toutes séries confondues
    n_points: int
    success: bool
    message: str
    spec: ModelSpec  # spec calée, valeurs de source « dataset »


def calibrate(
    spec: ModelSpec,
    paths: Sequence[str],
    observations: Sequence[Observation],
    dataset: str,
    bounds: Mapping[str, tuple[float, float]] | None = None,
) -> Calibration:
    """Moindres carrés non linéaires sur les grandeurs ``paths`` (valeurs de départ : la spec).

    ``dataset`` identifie le jeu de mesures : il devient la référence des valeurs calées.
    Les résidus de séries d'unités différentes sont additionnés tels quels : caler sur une
    seule grandeur physique à la fois, ou des séries d'ordres de grandeur comparables.
    """
    if not paths:
        raise ValueError("indiquer au moins une grandeur à caler")
    if not dataset.strip():
        raise ValueError("le jeu de mesures doit être identifié (référence des valeurs calées)")
    start = [quantity_at(spec, p) for p in paths]
    x0 = np.array([q.value for q in start])
    lo = np.array([(bounds or {}).get(p, (-np.inf, np.inf))[0] for p in paths])
    hi = np.array([(bounds or {}).get(p, (-np.inf, np.inf))[1] for p in paths])
    m = sum(o.values.size for o in observations)
    if m <= len(paths):
        raise ValueError(f"{m} mesures pour {len(paths)} grandeurs : il en faut davantage")

    def residuals(x: FloatArray) -> FloatArray:
        result = simulate_spec(_set(spec, paths, x))
        if result.status != "converged":
            return np.full(m, 1e30)
        return _residuals(result, observations)

    residuals(x0)  # erreurs de séries, d'unités ou d'horizon levées avant l'optimisation
    fit = least_squares(residuals, x0, bounds=(lo, hi), x_scale="jac")
    dof = m - len(paths)
    s2 = float(fit.fun @ fit.fun) / dof
    jac = np.asarray(fit.jac, dtype=np.float64)  # dense : jac_sparsity n'est pas fourni
    try:
        cov = np.linalg.inv(jac.T @ jac) * s2
        se = np.sqrt(np.diag(cov))
        corr = cov / np.outer(se, se)
    except np.linalg.LinAlgError:  # paramètres non identifiables séparément
        se = np.full(len(paths), np.inf)
        corr = np.full((len(paths), len(paths)), np.nan)
    half = student.ppf(0.975, dof) * se
    ref = f"calage sur {dataset}"
    fitted = spec
    for p, v in zip(paths, fit.x, strict=True):
        fitted = with_value(fitted, p, float(v), Source.DATASET, ref)
    return Calibration(
        paths=tuple(paths),
        units=tuple(q.unit for q in start),
        values=fit.x,
        standard_errors=se,
        confidence_95=np.column_stack([fit.x - half, fit.x + half]),
        correlation=corr,
        rmse=math.sqrt(float(fit.fun @ fit.fun) / m),
        n_points=m,
        success=bool(fit.success),
        message=str(fit.message),
        spec=fitted,
    )


@dataclass(frozen=True)
class Band:
    mean: FloatArray
    p025: FloatArray
    p50: FloatArray
    p975: FloatArray


@dataclass(frozen=True)
class Propagation:
    time_s: FloatArray
    series: dict[str, Band]
    outputs: dict[str, Band]
    runs: int
    failed: int


MAX_SAMPLES = 2000


def propagate(
    spec: ModelSpec, std: Mapping[str, float], samples: int = 200, seed: int = 0
) -> Propagation:
    """Monte-Carlo : chaque grandeur de ``std`` suit une loi normale (écart type dans son unité),
    tirages indépendants. Reproductible à graine égale. Les runs en échec sont comptés et exclus.
    """
    if not std:
        raise ValueError("indiquer au moins une grandeur incertaine")
    if not 10 <= samples <= MAX_SAMPLES:
        raise ValueError(f"entre 10 et {MAX_SAMPLES} tirages")
    if any(not (s > 0 and math.isfinite(s)) for s in std.values()):
        raise ValueError("les écarts types doivent être finis et strictement positifs")
    paths = list(std)
    mean = np.array([quantity_at(spec, p).value for p in paths])
    draws = np.random.default_rng(seed).normal(mean, [std[p] for p in paths], (samples, len(paths)))
    results = [simulate_spec(_set(spec, paths, x)) for x in draws]
    ok = [r for r in results if r.status == "converged"]
    if not ok:
        raise ValueError("aucun tirage n'a convergé")

    def band(stack: FloatArray) -> Band:
        p = np.percentile(stack, [2.5, 50, 97.5], axis=0)
        return Band(stack.mean(axis=0), p[0], p[1], p[2])

    return Propagation(
        time_s=ok[0].time_s,
        series={n: band(np.array([r.series[n] for r in ok])) for n in ok[0].series},
        outputs={n: band(np.array([r.outputs[n] for r in ok])) for n in ok[0].outputs},
        runs=len(results),
        failed=len(results) - len(ok),
    )
