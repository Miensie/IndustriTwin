"""Cinétique chimique en milieu homogène (cours §4) et identification par Kissinger (§4.4).

Réseau de réactions quelconque : dC/dt = N · r(C, T(t)), N matrice stœchiométrique. Intégré
en BDF par défaut : les réseaux à intermédiaires très réactifs (radicaux, §4.5) sont raides.
"""

import hashlib
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
import pint
from scipy.integrate import solve_ivp
from scipy.stats import linregress

from sim_core import __version__
from sim_core.contract import UNITS, FloatArray, RunResult, SolverStats
from sim_core.solver import ParameterError
from sim_core.spec import Kinetics, Law, ModelSpec, Quantity, stoichiometry

R_GAS = float(UNITS.Quantity(1.0, "molar_gas_constant").to("J/(mol*K)").magnitude)


def _si(q: Quantity, unit: str, name: str, problems: list[str]) -> float:
    try:
        return float(UNITS.Quantity(q.value, q.unit).to(unit).magnitude)
    except pint.errors.DimensionalityError:
        problems.append(f"{name} : unité « {q.unit} » incompatible avec « {unit} »")
        return float("nan")


def _constants(law: Law) -> dict[str, float]:
    return {n: c.for_expression()[0] for n, c in law.parameters.items()}


def simulate_kinetics(spec: ModelSpec) -> RunResult:
    model = spec.model
    assert isinstance(model, Kinetics)  # noqa: S101  # garanti par l'appelant
    problems: list[str] = []
    if spec.parameters or spec.initial_state:
        problems.append("un modèle kinetics décrit ses valeurs dans « model », pas dans parameters")
    if spec.study.horizon is None:
        problems.append("un modèle cinétique demande un horizon (study.horizon)")
        raise ParameterError(problems)
    horizon = _si(spec.study.horizon, "s", "horizon", problems)
    names = list(model.species)
    unit = model.unit
    c0 = np.array([_si(model.species[n], unit, f"species.{n}", problems) for n in names])
    rate_unit = f"({unit})/s"
    state = dict.fromkeys(names, unit) | {"T": "K"}
    rates = []
    for i, r in enumerate(model.reactions):
        if (
            UNITS.Quantity(1.0, r.rate.unit).dimensionality
            != UNITS.Quantity(1.0, rate_unit).dimensionality
        ):
            problems.append(
                f"réaction {i} : vitesse en « {r.rate.unit} », attendue en « {rate_unit} »"
            )
            continue
        scale = UNITS.Quantity(1.0, r.rate.unit).to(rate_unit).magnitude
        rates.append((r.rate.compile(state), _constants(r.rate), scale))
    nu = np.zeros((len(names), len(model.reactions)))
    for j, r in enumerate(model.reactions):
        for name, coef in stoichiometry(r.equation).items():
            nu[names.index(name), j] = coef

    temp = model.temperature
    temperature: Callable[[float], float]
    if isinstance(temp, Quantity):
        t_const = _si(temp, "K", "temperature", problems)
        temperature = lambda _t: t_const  # noqa: E731
    else:
        if UNITS.Quantity(1.0, temp.unit).dimensionality != UNITS.Quantity(1.0, "K").dimensionality:
            problems.append(f"temperature : loi en « {temp.unit} », attendue en K")
        program = temp.compile({"t": "s"})
        program_constants = _constants(temp)

        def temperature(t: float) -> float:
            return float(program.evaluate(program_constants | {"t": t}))

    threshold = None
    if model.threshold is not None:
        th = model.threshold
        threshold = (names.index(th.species), _si(th.value, unit, "threshold.value", problems))
    if not horizon > 0:
        problems.append("l'horizon doit être strictement positif")
    if problems:
        raise ParameterError(problems)

    def rhs(t: float, c: FloatArray) -> FloatArray:
        values = dict(zip(names, c, strict=True)) | {"T": temperature(t)}
        r = np.array([float(e.evaluate(k | values)) * s for e, k, s in rates])
        return np.asarray(nu @ r, dtype=np.float64)

    events = []
    if threshold is not None:
        index, level = threshold

        def crossing(_t: float, c: FloatArray) -> float:
            return float(c[index] - level)

        events.append(crossing)
    s = spec.study
    sol = solve_ivp(
        rhs,
        (0.0, horizon),
        c0,
        method=s.method or "BDF",
        rtol=s.rtol,
        atol=s.atol,
        dense_output=True,
        events=events or None,
    )
    time = np.linspace(0.0, horizon, s.n_points)
    dense = sol.sol
    ok = bool(sol.success) and dense is not None
    values = (
        np.asarray(dense(time), dtype=np.float64)
        if ok and dense is not None
        else np.full((len(names), time.size), np.nan)
    )
    ok = ok and bool(np.all(np.isfinite(values)))
    series = {n: values[i] for i, n in enumerate(names)}
    series["T"] = np.array([temperature(t) for t in time])
    units = dict.fromkeys(names, unit) | {"T": "K"}
    outputs = {}
    if threshold is not None:
        hits = sol.t_events[0] if ok and sol.t_events else []
        outputs["t_threshold"] = float(hits[0]) if len(hits) else float("nan")
    return RunResult(
        model_id=model.kind,
        model_version=__version__,
        sim_core_version=__version__,
        status="converged" if ok else "failed",
        message="Intégration terminée." if ok else f"Échec de l'intégration : {sol.message}",
        parameters={},
        initial_state=dict(zip(names, c0.tolist(), strict=True)),
        time_s=time,
        series=series,
        units=units,
        stats=SolverStats(
            method=s.method or "BDF",
            rtol=s.rtol,
            atol=s.atol,
            steps=len(sol.t) - 1,
            rhs_evaluations=int(sol.nfev),
            jacobian_evaluations=int(sol.njev),
        ),
        fingerprint=hashlib.sha256(f"{__version__}|{spec.model_dump_json()}".encode()).hexdigest(),
        outputs=outputs,
    )


@dataclass(frozen=True)
class KissingerResult:
    activation_energy: float  # J/mol
    standard_error: float  # J/mol, sur la pente de la régression
    pre_exponential: float  # 1/s, valable pour une réaction d'ordre 1
    r_squared: float


def kissinger(heating_rates: npt.ArrayLike, peak_temperatures: npt.ArrayLike) -> KissingerResult:
    """Méthode de Kissinger (§4.4) : ln(β/Tp²) = ln(A R/Ea) - Ea/(R Tp).

    ``heating_rates`` en K/s, ``peak_temperatures`` en K, au moins trois vitesses. L'erreur type
    vient de la régression : elle ne contient pas l'erreur de mesure de Tp.
    """
    beta = np.asarray(heating_rates, dtype=np.float64)
    tp = np.asarray(peak_temperatures, dtype=np.float64)
    if beta.size < 3 or beta.size != tp.size:
        raise ValueError("Kissinger demande au moins trois couples (vitesse, température de pic)")
    if np.any(beta <= 0) or np.any(tp <= 0):
        raise ValueError("vitesses et températures (K) doivent être strictement positives")
    fit = linregress(1.0 / tp, np.log(beta / tp**2))
    ea = -float(fit.slope) * R_GAS
    return KissingerResult(
        activation_energy=ea,
        standard_error=float(fit.stderr) * R_GAS,
        pre_exponential=float(np.exp(fit.intercept)) * ea / R_GAS,
        r_squared=float(fit.rvalue) ** 2,
    )
