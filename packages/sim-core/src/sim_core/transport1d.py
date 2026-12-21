"""Transport 1D transitoire : conduction (``heat1d``) et diffusion-réaction (``diffusion1d``).

Une seule équation, c(u) du/dt = (1/r^m) d/dr (r^m kappa du/dr) + s(u), m = 0, 1, 2 (plaque,
cylindre, sphère) : chaleur (u = T, c = rho cp, kappa = k) ou matière (u = C, c = 1, kappa = D).
Cours §5.2 à §5.4, §6, §7 et §11.

Volumes finis conservatifs centrés sur les mailles (méthode des lignes), intégration BDF avec
la structure tridiagonale de la jacobienne (§3.4). Entre deux mailles, le flux est celui de
deux résistances en série ; il porte sur l'activité u / S, si bien qu'à une interface entre
couches la concentration saute selon le coefficient de partage (§6.5). Ordre 2 en espace,
vérifié par ``convergence_study``.

Unités internes : SI de base pour le temps, l'espace, les propriétés et la température (K) ;
la concentration reste dans l'unité déclarée par le modèle.
"""

import hashlib
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
import pint
from scipy.integrate import solve_ivp
from scipy.sparse import diags, lil_matrix

from sim_core import __version__
from sim_core.contract import UNITS, FloatArray, RunResult, SolverStats
from sim_core.solver import ParameterError
from sim_core.spec import Boundary, Diffusion1D, Heat1D, Law, MassBoundary, ModelSpec, Quantity

_M = {"slab": 0, "cylinder": 1, "sphere": 2}
Fn = Callable[[FloatArray], FloatArray]


def _req(q: Quantity | None) -> Quantity:
    assert q is not None  # noqa: S101  # garanti par le validateur de la frontière
    return q


class _Units:
    """Conversion des valeurs d'une spécification ; accumule les problèmes au lieu de lever."""

    def __init__(self) -> None:
        self.problems: list[str] = []
        self.constants: dict[str, float] = {}  # variables d'état constantes (T isotherme)

    def si(self, q: Quantity, expected: str, name: str) -> float:
        try:
            return float(UNITS.Quantity(q.value, q.unit).to(expected).magnitude)
        except pint.errors.DimensionalityError:
            self.problems.append(f"{name} : unité « {q.unit} » incompatible avec « {expected} »")
            return float("nan")

    def law(
        self, p: Quantity | Law, expected: str, name: str, state: dict[str, str], field_var: str
    ) -> Fn:
        """Grandeur dans l'unité ``expected``, fonction du champ ``field_var`` (T ou C)."""
        if isinstance(p, Quantity):
            value = self.si(p, expected, name)
            return lambda u: np.full_like(u, value)
        if (
            UNITS.Quantity(1.0, p.unit).dimensionality
            != UNITS.Quantity(1.0, expected).dimensionality
        ):
            self.problems.append(f"{name} : unité « {p.unit} » incompatible avec « {expected} »")
            return lambda u: np.full_like(u, np.nan)
        expr = p.compile(state)
        constants = {n: c.for_expression()[0] for n, c in p.parameters.items()}
        scale = UNITS.Quantity(1.0, p.unit).to(expected).magnitude
        fixed = dict(self.constants)
        return lambda u: expr.evaluate(constants | fixed | {field_var: u}) * scale


@dataclass(frozen=True)
class _Layer:
    thickness: float
    cells: int
    capacity: Fn
    conductivity: Fn
    solubility: float
    initial: float


@dataclass(frozen=True)
class _Side:
    kind: str  # value | flux | convection | symmetry | reservoir
    value: float = 0.0  # valeur imposée, flux ou valeur du milieu
    h: float = 0.0
    depth: float = 0.0
    partition: float = 1.0


@dataclass(frozen=True)
class _Problem:
    m: int
    layers: tuple[_Layer, ...]
    inner: _Side
    outer: _Side
    source: Fn | None
    reservoirs: tuple[float, ...]  # concentrations initiales des réservoirs (intérieur, extérieur)
    faces: FloatArray = field(init=False)
    slices: tuple[slice, ...] = field(init=False)

    def __post_init__(self) -> None:
        edges = np.concatenate(([0.0], np.cumsum([la.thickness for la in self.layers])))
        faces, slices, start = [np.array([0.0])], [], 0
        for la, a, b in zip(self.layers, edges[:-1], edges[1:], strict=True):
            faces.append(np.linspace(a, b, la.cells + 1)[1:])
            slices.append(slice(start, start + la.cells))
            start += la.cells
        object.__setattr__(self, "faces", np.concatenate(faces))
        object.__setattr__(self, "slices", tuple(slices))

    @property
    def n(self) -> int:
        return self.faces.size - 1

    @property
    def length(self) -> float:
        return float(self.faces[-1])


def _per_cell(p: _Problem, u: FloatArray, which: str) -> FloatArray:
    out = np.empty_like(u)
    for la, sl in zip(p.layers, p.slices, strict=True):
        out[sl] = getattr(la, which)(u[sl])
    return out


BoundaryFn = Callable[[FloatArray], tuple[float, float, float, float]]


def _system(p: _Problem) -> tuple[Callable[[float, FloatArray], FloatArray], BoundaryFn]:
    """Second membre, et fonction qui rend (surfaces, flux entrants) pour un état."""
    m = p.m
    area = p.faces**m
    volume = (p.faces[1:] ** (m + 1) - p.faces[:-1] ** (m + 1)) / (m + 1)
    half = np.diff(p.faces) / 2
    sol = np.concatenate([np.full(la.cells, la.solubility) for la in p.layers])
    res_index: dict[str, int | None] = {"inner": None, "outer": None}
    k = p.n
    for side in ("inner", "outer"):
        if getattr(p, side).kind == "reservoir":
            res_index[side] = k
            k += 1

    def inflow(side: _Side, uc: float, kc: float, d: float, res: float | None) -> float:
        if side.kind == "value":
            return kc * (side.value - uc) / d
        if side.kind == "flux":
            return side.value
        if side.kind == "convection":
            return (side.value - uc) / (1.0 / side.h + d / kc)
        if side.kind == "reservoir":
            assert res is not None  # noqa: S101
            return kc * (side.partition * res - uc) / d
        return 0.0

    def boundary(y: FloatArray) -> tuple[float, float, float, float]:
        """Flux entrant (intérieur, extérieur) et valeurs de surface côté matériau."""
        u = y[: p.n]
        kappa = _per_cell(p, u, "conductivity")
        values = []
        for side, i, j in ((p.inner, 0, 1), (p.outer, -1, -2)):
            idx = res_index["inner" if side is p.inner else "outer"]
            res = None if idx is None else float(y[idx])
            q_in = inflow(side, float(u[i]), float(kappa[i]), float(half[i]), res)
            if side.kind == "symmetry":
                surface = (9.0 * u[i] - u[j]) / 8.0  # profil pair : u = a + b r²
            elif side.kind == "value":
                surface = side.value
            elif side.kind == "reservoir":
                surface = side.partition * (res or 0.0)
            else:
                surface = u[i] + q_in * half[i] / kappa[i]
            values.append((q_in, float(surface)))
        return values[0][0], values[1][0], values[0][1], values[1][1]

    def rhs(_t: float, y: FloatArray) -> FloatArray:
        u = y[: p.n]
        kappa = _per_cell(p, u, "conductivity")
        resistance = half / (kappa * sol)
        flux = np.empty(p.n + 1)  # densité de flux dans le sens +r, aux faces
        flux[1:-1] = (u[:-1] / sol[:-1] - u[1:] / sol[1:]) / (resistance[:-1] + resistance[1:])
        q_inner, q_outer, _, _ = boundary(y)
        flux[0], flux[-1] = q_inner, -q_outer
        dudt = (area[:-1] * flux[:-1] - area[1:] * flux[1:]) / volume
        if p.source is not None:
            dudt = dudt + p.source(u)
        dudt = dudt / _per_cell(p, u, "capacity")
        extra = []
        for side, q in ((p.inner, q_inner), (p.outer, q_outer)):
            if side.kind == "reservoir":
                extra.append(-q / side.depth)  # ce qui entre dans le matériau quitte le milieu
        return np.concatenate([dudt, extra]) if extra else dudt

    return rhs, boundary


@dataclass(frozen=True)
class _Solution:
    time: FloatArray
    positions: FloatArray
    field: FloatArray  # (instants, positions)
    mean: FloatArray
    q_inner: FloatArray
    q_outer: FloatArray
    reservoirs: dict[str, FloatArray]
    t_threshold: float | None
    ok: bool
    message: str
    stats: tuple[int, int, int]


def _solve(
    p: _Problem,
    spec: ModelSpec,
    horizon: float,
    threshold: tuple[float | None, float] | None,
) -> _Solution:
    rhs, boundary = _system(p)
    centres = 0.5 * (p.faces[:-1] + p.faces[1:])
    positions = np.concatenate(([0.0], centres, [p.length]))
    volume = (p.faces[1:] ** (p.m + 1) - p.faces[:-1] ** (p.m + 1)) / (p.m + 1)

    def profile(y: FloatArray) -> FloatArray:
        _, _, left, right = boundary(y)
        return np.concatenate(([left], y[: p.n], [right]))

    def mean(y: FloatArray) -> float:
        return float(np.dot(y[: p.n], volume) / volume.sum())

    events = []
    if threshold is not None:
        x_ev, v_ev = threshold

        def crossing(_t: float, y: FloatArray) -> float:
            value = mean(y) if x_ev is None else float(np.interp(x_ev, positions, profile(y)))
            return value - v_ev

        events.append(crossing)

    u0 = np.concatenate([np.full(la.cells, la.initial) for la in p.layers])
    y0 = np.concatenate([u0, np.asarray(p.reservoirs, dtype=np.float64)])
    size = y0.size
    sparsity = lil_matrix(diags([1.0, 1.0, 1.0], [-1, 0, 1], shape=(size, size)))
    for k in range(p.n, size):  # un réservoir est couplé à la maille de sa frontière
        cell = 0 if (k == p.n and p.inner.kind == "reservoir") else p.n - 1
        sparsity[k, cell] = sparsity[cell, k] = 1.0
    s = spec.study
    sol = solve_ivp(
        rhs,
        (0.0, horizon),
        y0,
        method=s.method or "BDF",
        rtol=s.rtol,
        atol=s.atol,
        dense_output=True,
        jac_sparsity=sparsity,
        events=events or None,
    )
    time = np.linspace(0.0, horizon, s.n_points)
    dense = sol.sol
    ok = bool(sol.success) and dense is not None
    states = (
        np.asarray(dense(time), dtype=np.float64)
        if ok and dense is not None
        else np.full((size, time.size), np.nan)
    )
    columns = [states[:, j] for j in range(time.size)]
    fields = np.array([profile(y) for y in columns])
    fluxes = np.array([boundary(y)[:2] for y in columns])
    ok = ok and bool(np.all(np.isfinite(fields)))
    reservoirs = {}
    k = p.n
    for name, side in (("inner", p.inner), ("outer", p.outer)):
        if side.kind == "reservoir":
            reservoirs[name] = states[k]
            k += 1
    t_threshold = None
    if threshold is not None:
        hits = sol.t_events[0] if ok and sol.t_events else []
        t_threshold = float(hits[0]) if len(hits) else float("nan")  # NaN : jamais franchi
    return _Solution(
        time=time,
        positions=positions,
        field=fields,
        mean=np.array([mean(y) for y in columns]),
        q_inner=fluxes[:, 0],
        q_outer=fluxes[:, 1],
        reservoirs=reservoirs,
        t_threshold=t_threshold,
        ok=ok,
        message="Intégration terminée." if ok else f"Échec de l'intégration : {sol.message}",
        stats=(len(sol.t) - 1, int(sol.nfev), int(sol.njev)),
    )


def _common_checks(spec: ModelSpec, u: _Units) -> float:
    if spec.parameters or spec.initial_state:
        u.problems.append("un modèle 1D décrit ses valeurs dans « model », pas dans parameters")
    if spec.study.horizon is None:
        u.problems.append("un modèle transitoire demande un horizon (study.horizon)")
        return float("nan")
    horizon = u.si(spec.study.horizon, "s", "horizon")
    if not horizon > 0:
        u.problems.append("l'horizon doit être strictement positif")
    return horizon


def _heat_problem(model: Heat1D, u: _Units, refine: int) -> tuple[_Problem, str]:
    state = {"T": "K"}
    k = u.law(model.conductivity, "W/(m*K)", "conductivity", state, "T")
    rho = u.law(model.density, "kg/m**3", "density", state, "T")
    cp = u.law(model.heat_capacity, "J/(kg*K)", "heat_capacity", state, "T")

    def side(b: Boundary, name: str) -> _Side:
        kind = b.kind
        if kind == "temperature":
            return _Side("value", u.si(_req(b.temperature), "K", f"{name}.temperature"))
        if kind == "flux":
            return _Side("flux", u.si(_req(b.flux), "W/m**2", f"{name}.flux"))
        if kind == "convection":
            return _Side(
                "convection",
                u.si(_req(b.ambient), "K", f"{name}.ambient"),
                h=u.si(_req(b.h), "W/(m**2*K)", f"{name}.h"),
            )
        return _Side("symmetry")

    layer = _Layer(
        thickness=u.si(model.size, "m", "size"),
        cells=model.cells * refine,
        capacity=lambda t: rho(t) * cp(t),
        conductivity=k,
        solubility=1.0,
        initial=u.si(model.initial_temperature, "K", "initial_temperature"),
    )
    return _Problem(
        m=_M[model.geometry],
        layers=(layer,),
        inner=side(model.inner, "inner"),
        outer=side(model.outer, "outer"),
        source=None,
        reservoirs=(),
    ), "K"


def _diffusion_problem(model: Diffusion1D, u: _Units, refine: int) -> tuple[_Problem, str]:
    unit = model.unit
    u.constants = {"T": u.si(model.temperature, "K", "temperature")}
    state = {"C": unit, "T": "K"}
    total = sum(
        u.si(la.thickness, "m", f"layers.{i}.thickness") for i, la in enumerate(model.layers)
    )
    layers = []
    for i, la in enumerate(model.layers):
        thickness = u.si(la.thickness, "m", f"layers.{i}.thickness")
        cells = la.cells or (max(4, round(model.cells * thickness / total)) if total > 0 else 4)
        solubility = (
            1.0
            if la.solubility is None
            else u.si(la.solubility, "dimensionless", f"layers.{i}.solubility")
        )
        if not solubility > 0:
            u.problems.append(f"layers.{i}.solubility doit être strictement positive")
        layers.append(
            _Layer(
                thickness=thickness,
                cells=cells * refine,
                capacity=np.ones_like,
                conductivity=u.law(la.diffusivity, "m**2/s", f"layers.{i}.diffusivity", state, "C"),
                solubility=solubility,
                initial=u.si(la.initial, unit, f"layers.{i}.initial"),
            )
        )
    flux_unit = f"({unit})*m/s"

    def side(b: MassBoundary, name: str) -> tuple[_Side, float | None]:
        kind = b.kind
        if kind == "concentration":
            return _Side("value", u.si(_req(b.concentration), unit, f"{name}.concentration")), None
        if kind == "flux":
            return _Side("flux", u.si(_req(b.flux), flux_unit, f"{name}.flux")), None
        if kind == "convection":
            return _Side(
                "convection",
                u.si(_req(b.ambient), unit, f"{name}.ambient"),
                h=u.si(_req(b.h), "m/s", f"{name}.h"),
            ), None
        if kind == "reservoir":
            depth = u.si(_req(b.depth), "m", f"{name}.depth")
            if not depth > 0:
                u.problems.append(f"{name}.depth doit être strictement positive")
            return _Side(
                "reservoir",
                depth=depth,
                partition=u.si(_req(b.partition), "dimensionless", f"{name}.partition"),
            ), u.si(_req(b.initial), unit, f"{name}.initial")
        return _Side("symmetry"), None

    inner, r_in = side(model.inner, "inner")
    outer, r_out = side(model.outer, "outer")
    source = None
    if model.reaction is not None:
        source = u.law(model.reaction, f"({unit})/s", "reaction", state, "C")
    return _Problem(
        m=_M[model.geometry],
        layers=tuple(layers),
        inner=inner,
        outer=outer,
        source=source,
        reservoirs=tuple(r for r in (r_in, r_out) if r is not None),
    ), unit


def _fingerprint(spec: ModelSpec, refine: int) -> str:
    payload = f"{__version__}|{refine}|{spec.model_dump_json()}"
    return hashlib.sha256(payload.encode()).hexdigest()


def simulate_1d(spec: ModelSpec, refine: int = 1) -> RunResult:
    """Résout une spécification ``heat1d`` ou ``diffusion1d``. ``refine`` multiplie le nombre
    de mailles de chaque couche (étude de convergence)."""
    model = spec.model
    assert isinstance(model, Heat1D | Diffusion1D)  # noqa: S101  # garanti par l'appelant
    u = _Units()
    horizon = _common_checks(spec, u)
    if isinstance(model, Heat1D):
        p, unit = _heat_problem(model, u, refine)
        symbol = "T"
    else:
        p, unit = _diffusion_problem(model, u, refine)
        symbol = "C"
    probes = [u.si(q, "m", f"probes.{i}") for i, q in enumerate(model.probes)]
    threshold = None
    if model.threshold is not None:
        th = model.threshold
        x = None if th.position is None else u.si(th.position, "m", "threshold.position")
        threshold = (x, u.si(th.value, unit, "threshold.value"))
    if not u.problems:
        for la in p.layers:
            if not la.thickness > 0:
                u.problems.append("les épaisseurs doivent être strictement positives")
        for x in [*probes, *([threshold[0]] if threshold and threshold[0] is not None else [])]:
            if not 0.0 <= x <= p.length:
                u.problems.append(f"position {x:g} m hors du domaine [0, {p.length:g}] m")
    if u.problems:
        raise ParameterError(u.problems)

    r = _solve(p, spec, horizon, threshold)
    probes = probes or [0.0, p.length]
    series = {
        f"{symbol}(x={x:g} m)": np.array([np.interp(x, r.positions, row) for row in r.field])
        for x in probes
    }
    series[f"{symbol} moyen"] = r.mean
    flux_unit = "W/m**2" if symbol == "T" else f"({unit})*m/s"
    series["flux entrant (x=0)"] = r.q_inner
    series[f"flux entrant (x={p.length:g} m)"] = r.q_outer
    units = dict.fromkeys(series, unit) | {
        "flux entrant (x=0)": flux_unit,
        f"flux entrant (x={p.length:g} m)": flux_unit,
    }
    for name, values in r.reservoirs.items():
        key = f"{symbol} du milieu ({'intérieur' if name == 'inner' else 'extérieur'})"
        series[key], units[key] = values, unit
    steps, nfev, njev = r.stats
    s = spec.study
    return RunResult(
        model_id=model.kind,
        model_version=__version__,
        sim_core_version=__version__,
        status="converged" if r.ok else "failed",
        message=r.message,
        parameters={},
        initial_state={},
        time_s=r.time,
        series=series,
        units=units,
        stats=SolverStats(
            method=s.method or "BDF",
            rtol=s.rtol,
            atol=s.atol,
            steps=steps,
            rhs_evaluations=nfev,
            jacobian_evaluations=njev,
        ),
        fingerprint=_fingerprint(spec, refine),
        position_m=r.positions,
        outputs={} if r.t_threshold is None else {"t_threshold": r.t_threshold},
        field_tx=r.field,
    )


@dataclass(frozen=True)
class ConvergenceReport:
    cells_factor: tuple[int, ...]  # multiplicateur du maillage à chaque niveau
    values: tuple[float, ...]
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
    """Résout en doublant le maillage ``levels`` fois et mesure l'ordre observé.

    Grandeur suivie : le temps de franchissement du seuil s'il est défini, sinon la première
    sonde à la fin de l'horizon. L'intégration en temps est resserrée pour que l'erreur mesurée
    soit celle de l'espace.
    """
    tight = spec.model_copy(
        update={"study": spec.study.model_copy(update={"rtol": 1e-10, "atol": 1e-10})}
    )
    factors = tuple(2**i for i in range(levels))
    results = [simulate_1d(tight, f) for f in factors]
    if "t_threshold" in results[0].outputs:
        quantity = "t_threshold"
        values = tuple(r.outputs[quantity] for r in results)
    else:
        quantity = next(iter(results[0].series))
        values = tuple(float(r.series[quantity][-1]) for r in results)
    a, b, c = values[-3:]
    order = float(np.log2(abs(a - b) / abs(b - c)))
    richardson = c + (c - b) / (2**order - 1)
    return ConvergenceReport(
        cells_factor=factors,
        values=values,
        quantity=quantity,
        observed_order=order,
        expected_order=2.0,
        richardson=float(richardson),
        error_estimate=float(abs(c - richardson)),
    )
