"""Conduction thermique transitoire 1D : plaque, cylindre, sphère (cours §5.2 à §5.4).

Volumes finis conservatifs centrés sur les mailles (méthode des lignes), conductivité aux faces
évaluée à la température moyenne des deux mailles (§6.4), intégration BDF avec la structure
tridiagonale de la jacobienne (§3.4). Toutes les grandeurs internes sont en SI de base (K, m, s).

Conditions aux frontières : la face de frontière est à une demi-maille du centre de la maille
voisine ; le schéma est d'ordre 2 en espace (vérifié par ``convergence_study``).
"""

import hashlib
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import pint
from scipy.integrate import solve_ivp
from scipy.sparse import diags

from sim_core import __version__
from sim_core.contract import UNITS, FloatArray, RunResult, SolverStats
from sim_core.expressions import parse_expression
from sim_core.solver import ParameterError
from sim_core.spec import Boundary, Heat1D, ModelSpec, Property, Quantity, TemperatureDependent

_M = {"slab": 0, "cylinder": 1, "sphere": 2}
PropertyFn = Callable[[FloatArray], FloatArray]


def _si(q: Quantity, expected: str, name: str, problems: list[str]) -> float:
    try:
        return float(UNITS.Quantity(q.value, q.unit).to(expected).magnitude)
    except pint.errors.DimensionalityError:
        problems.append(f"{name} : unité « {q.unit} » incompatible avec « {expected} »")
        return float("nan")


def _property(p: Property, expected: str, name: str, problems: list[str]) -> PropertyFn:
    """Propriété en SI de base, fonction de T (K) ; constante si ``p`` est une Quantity."""
    if isinstance(p, Quantity):
        value = _si(p, expected, name, problems)
        return lambda t: np.full_like(t, value)
    if UNITS.Quantity(1.0, p.unit).dimensionality != UNITS.Quantity(1.0, expected).dimensionality:
        problems.append(f"{name} : unité « {p.unit} » incompatible avec « {expected} »")
    converted = {n: c.for_expression() for n, c in p.parameters.items()}
    expr = parse_expression(
        p.expression, p.unit, {"T": "K"} | {n: u for n, (_, u) in converted.items()}
    )
    constants = {n: v for n, (v, _) in converted.items()}
    scale = UNITS.Quantity(1.0, p.unit).to(expected).magnitude
    return lambda t: expr.evaluate(constants | {"T": t}) * scale


@dataclass(frozen=True)
class _Problem:
    """Problème discrétisé : tout ce qu'il faut pour intégrer, en SI."""

    m: int
    length: float
    faces: FloatArray
    centres: FloatArray
    area: FloatArray  # aire des faces (facteur rᵐ, la constante 2π ou 4π se simplifie)
    volume: FloatArray
    k: PropertyFn
    rho_cp: PropertyFn
    inner: dict[str, float]
    outer: dict[str, float]
    inner_kind: str
    outer_kind: str
    t0: float


def _boundary(b: Boundary, name: str, problems: list[str]) -> dict[str, float]:
    out = {}
    if b.temperature is not None:
        out["T"] = _si(b.temperature, "K", f"{name}.temperature", problems)
    if b.flux is not None:
        out["q"] = _si(b.flux, "W/m**2", f"{name}.flux", problems)
    if b.h is not None:
        out["h"] = _si(b.h, "W/(m**2*K)", f"{name}.h", problems)
    if b.ambient is not None:
        out["T"] = _si(b.ambient, "K", f"{name}.ambient", problems)
    return out


def _discretize(model: Heat1D, cells: int) -> _Problem:
    problems: list[str] = []
    length = _si(model.size, "m", "size", problems)
    k = _property(model.conductivity, "W/(m*K)", "conductivity", problems)
    rho = _property(model.density, "kg/m**3", "density", problems)
    cp = _property(model.heat_capacity, "J/(kg*K)", "heat_capacity", problems)
    t0 = _si(model.initial_temperature, "K", "initial_temperature", problems)
    inner = _boundary(model.inner, "inner", problems)
    outer = _boundary(model.outer, "outer", problems)
    if not length > 0:
        problems.append("size doit être strictement positif")
    if problems:
        raise ParameterError(problems)
    m = _M[model.geometry]
    faces = np.linspace(0.0, length, cells + 1)
    return _Problem(
        m=m,
        length=length,
        faces=faces,
        centres=0.5 * (faces[:-1] + faces[1:]),
        area=faces**m,
        volume=(faces[1:] ** (m + 1) - faces[:-1] ** (m + 1)) / (m + 1),
        k=k,
        rho_cp=lambda t: rho(t) * cp(t),
        inner=inner,
        outer=outer,
        inner_kind=model.inner.kind,
        outer_kind=model.outer.kind,
        t0=t0,
    )


def _inflow(
    kind: str, bc: dict[str, float], tc: FloatArray, kc: FloatArray, d: float
) -> FloatArray:
    """Densité de flux entrant par une frontière (W/m²), maille voisine à la distance ``d``."""
    if kind == "temperature":
        return kc * (bc["T"] - tc) / d
    if kind == "flux":
        return np.full_like(tc, bc["q"])
    if kind == "convection":
        return (bc["T"] - tc) / (1.0 / bc["h"] + d / kc)
    return np.zeros_like(tc)  # symétrie


def _rhs(p: _Problem) -> Callable[[float, FloatArray], FloatArray]:
    dx = p.faces[1] - p.faces[0]

    def rhs(_t: float, temp: FloatArray) -> FloatArray:
        flux = np.empty(temp.size + 1)  # densité de flux dans le sens +r, aux faces
        k_faces = p.k(0.5 * (temp[:-1] + temp[1:]))
        flux[1:-1] = -k_faces * (temp[1:] - temp[:-1]) / dx
        ends = temp[[0, -1]]
        k_ends = p.k(ends)
        flux[0] = _inflow(p.inner_kind, p.inner, ends[:1], k_ends[:1], dx / 2)[0]
        flux[-1] = -_inflow(p.outer_kind, p.outer, ends[1:], k_ends[1:], dx / 2)[0]
        net = p.area[:-1] * flux[:-1] - p.area[1:] * flux[1:]
        return net / (p.rho_cp(temp) * p.volume)

    return rhs


def _surface(p: _Problem, temp: FloatArray) -> tuple[FloatArray, FloatArray]:
    """Températures aux deux frontières, d'ordre 2 ; ``temp`` est (mailles, instants)."""
    dx = p.faces[1] - p.faces[0]
    d = dx / 2

    def side(kind: str, bc: dict[str, float], tc: FloatArray, tn: FloatArray) -> FloatArray:
        if kind == "symmetry":
            return (9.0 * tc - tn) / 8.0  # profil pair : T = a + b r², ajusté sur deux mailles
        if kind == "temperature":
            return np.full_like(tc, bc["T"])
        return np.asarray(tc + _inflow(kind, bc, tc, p.k(tc), d) * d / p.k(tc), dtype=np.float64)

    return (
        side(p.inner_kind, p.inner, temp[0], temp[1]),
        side(p.outer_kind, p.outer, temp[-1], temp[-2]),
    )


def _fingerprint(spec: ModelSpec) -> str:
    payload = f"{__version__}|{spec.model_dump_json()}"
    return hashlib.sha256(payload.encode()).hexdigest()


def simulate_heat1d(spec: ModelSpec, cells: int | None = None) -> RunResult:
    """Résout une spécification ``Heat1D`` ; ``cells`` remplace le maillage (convergence)."""
    model = spec.model
    assert isinstance(model, Heat1D)  # noqa: S101  # garanti par l'appelant
    problems = []
    if spec.parameters or spec.initial_state:
        problems.append("un modèle heat1d décrit ses valeurs dans « model », pas dans parameters")
    if spec.study.horizon is None:
        problems.append("un modèle transitoire demande un horizon (study.horizon)")
    if problems:
        raise ParameterError(problems)
    assert spec.study.horizon is not None  # noqa: S101
    horizon = _si(spec.study.horizon, "s", "horizon", problems)
    probe_m = [_si(q, "m", f"probes.{i}", problems) for i, q in enumerate(model.probes)]
    threshold = None
    if model.threshold is not None:
        threshold = (
            _si(model.threshold.position, "m", "threshold.position", problems),
            _si(model.threshold.temperature, "K", "threshold.temperature", problems),
        )
    p = _discretize(model, cells or model.cells)
    for x in [*probe_m, *([threshold[0]] if threshold else [])]:
        if not 0.0 <= x <= p.length:
            problems.append(f"position {x:g} m hors du domaine [0, {p.length:g}] m")
    if not horizon > 0:
        problems.append("l'horizon doit être strictement positif")
    if problems:
        raise ParameterError(problems)

    positions = np.concatenate(([0.0], p.centres, [p.length]))

    def profile(temp: FloatArray) -> FloatArray:
        """Profil complet (frontières incluses) ; ``temp`` est (mailles, instants)."""
        left, right = _surface(p, temp)
        return np.vstack([left, temp, right])

    def at(x: float, temp: FloatArray) -> FloatArray:
        full = profile(temp)
        return np.array([np.interp(x, positions, full[:, j]) for j in range(full.shape[1])])

    events = []
    if threshold is not None:
        x_ev, t_ev = threshold

        def crossing(_t: float, temp: FloatArray) -> float:
            return float(at(x_ev, temp[:, None])[0] - t_ev)

        events.append(crossing)

    n = p.centres.size
    s = spec.study
    sol = solve_ivp(
        _rhs(p),
        (0.0, horizon),
        np.full(n, p.t0),
        method=s.method or "BDF",
        rtol=s.rtol,
        atol=s.atol,
        dense_output=True,
        jac_sparsity=diags([1.0, 1.0, 1.0], [-1, 0, 1], shape=(n, n)),
        events=events or None,
    )
    time = np.linspace(0.0, horizon, s.n_points)
    dense = sol.sol
    ok = bool(sol.success) and dense is not None
    temp = (
        np.asarray(dense(time), dtype=np.float64)
        if ok and dense is not None
        else np.full((n, time.size), np.nan)
    )
    field = profile(temp).T
    ok = ok and bool(np.all(np.isfinite(field)))

    probes = probe_m or [0.0, p.length]
    series = {
        f"T(x={x:g} m)": np.array([np.interp(x, positions, row) for row in field]) for x in probes
    }
    outputs: dict[str, float] = {}
    if threshold is not None:
        hits = sol.t_events[0] if ok and sol.t_events else []
        # NaN : seuil jamais franchi pendant l'horizon (pas une erreur de calcul).
        outputs["t_threshold"] = float(hits[0]) if len(hits) else float("nan")

    return RunResult(
        model_id="heat1d",
        model_version=__version__,
        sim_core_version=__version__,
        status="converged" if ok else "failed",
        message="Intégration terminée." if ok else f"Échec de l'intégration : {sol.message}",
        parameters={},
        initial_state={"T0": p.t0},
        time_s=time,
        series=series,
        units=dict.fromkeys(series, "K"),
        stats=SolverStats(
            method=s.method or "BDF",
            rtol=s.rtol,
            atol=s.atol,
            steps=len(sol.t) - 1,
            rhs_evaluations=int(sol.nfev),
            jacobian_evaluations=int(sol.njev),
        ),
        fingerprint=_fingerprint(spec),
        position_m=positions,
        outputs=outputs,
        field_tx=field,
    )


@dataclass(frozen=True)
class ConvergenceReport:
    cells: tuple[int, ...]
    values: tuple[float, ...]  # grandeur suivie à chaque raffinement
    quantity: str
    observed_order: float  # ordre observé sur les trois maillages les plus fins
    expected_order: float
    richardson: float  # estimation extrapolée de la grandeur
    error_estimate: float  # |valeur la plus fine - extrapolation|

    @property
    def verified(self) -> bool:
        """L'ordre observé est celui du schéma (cours §10.2), à 0,3 près."""
        return abs(self.observed_order - self.expected_order) < 0.3


def convergence_study(spec: ModelSpec, levels: int = 3) -> ConvergenceReport:
    """Résout sur ``levels`` maillages (doublés à chaque fois) et mesure l'ordre observé.

    Grandeur suivie : le temps de franchissement du seuil s'il est défini, sinon la température
    de la première sonde à la fin de l'horizon. L'intégration en temps est resserrée pour que
    l'erreur mesurée soit celle de l'espace.
    """
    model = spec.model
    assert isinstance(model, Heat1D)  # noqa: S101
    tight = spec.model_copy(
        update={"study": spec.study.model_copy(update={"rtol": 1e-10, "atol": 1e-10})}
    )
    cells = tuple(model.cells * 2**i for i in range(levels))
    if model.threshold is not None:
        quantity = "t_threshold"
        values = tuple(simulate_heat1d(tight, c).outputs[quantity] for c in cells)
    else:
        results = [simulate_heat1d(tight, c) for c in cells]
        quantity = next(iter(results[0].series))
        values = tuple(float(r.series[quantity][-1]) for r in results)
    a, b, c = values[-3:]
    order = float(np.log2(abs(a - b) / abs(b - c)))
    richardson = c + (c - b) / (2**order - 1)
    return ConvergenceReport(
        cells=cells,
        values=values,
        quantity=quantity,
        observed_order=order,
        expected_order=2.0,
        richardson=float(richardson),
        error_estimate=float(abs(c - richardson)),
    )


__all__ = ["ConvergenceReport", "TemperatureDependent", "convergence_study", "simulate_heat1d"]
