"""Étude par éléments finis décrite par une spécification validée (docs/v2 F17 à F19).

Comme la ModelSpec de sim-core : chaque valeur physique est une grandeur avec unité et source
(sim_core.spec.Quantity) ; les coordonnées de la géométrie sont dans l'unité de la géométrie.
Températures converties en kelvins pour le calcul ; les résultats sont en unités SI.
"""

import math
from dataclasses import dataclass
from typing import Literal, Self

import numpy as np
import pint
from pydantic import Field, model_validator
from sim_core.contract import UNITS
from sim_core.spec import Quantity

from engine_fem.fem import (
    ElasticProblem,
    ElasticResult,
    FemError,
    HeatProblem,
    HeatResult,
    discretize,
    solve_elasticity,
    solve_heat,
)
from engine_fem.geometry import Geometry, Mesh, Name, _Strict, build_mesh


class Material(_Strict):
    """Propriétés d'une sélection de domaines ; seules celles des physiques actives sont exigées."""

    domains: Name
    conductivity: Quantity | None = None  # W/(m·K)
    density: Quantity | None = None  # kg/m³
    heat_capacity: Quantity | None = None  # J/(kg·K)
    young: Quantity | None = None  # Pa
    poisson: Quantity | None = None  # sans dimension
    expansion: Quantity | None = None  # 1/K


class HeatBoundary(_Strict):
    boundary: Name
    kind: Literal["temperature", "convection", "flux"]
    value: Quantity  # température imposée, température extérieure, ou flux entrant (W/m²)
    h: Quantity | None = None  # W/(m²·K), convection uniquement

    @model_validator(mode="after")
    def _check(self) -> Self:
        if (self.kind == "convection") != (self.h is not None):
            raise ValueError(
                f"« {self.boundary} » : h est requis pour la convection, et seulement là"
            )
        return self


class InitialTemperature(_Strict):
    domains: Name
    value: Quantity


class Heat(_Strict):
    """Stationnaire sans ``horizon`` ; sinon transitoire (Euler implicite, pas ``step``)."""

    boundaries: list[HeatBoundary] = Field(default_factory=list)
    # Liste ordonnée : aux nœuds communs à deux domaines, le dernier cité l'emporte. Pas de
    # dictionnaire ici, PostgreSQL (JSONB) ne conserve pas l'ordre des clés.
    initial: list[InitialTemperature] = Field(default_factory=list)
    horizon: Quantity | None = None
    step: Quantity | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if (self.horizon is None) != (self.step is None):
            raise ValueError("régime transitoire : indiquer l'horizon et le pas de temps")
        if self.horizon is not None and not self.initial:
            raise ValueError("régime transitoire : indiquer l'état initial de chaque domaine")
        return self


class Support(_Strict):
    boundary: Name
    components: list[Literal["x", "y", "z"]] = Field(min_length=1)


class Traction(_Strict):
    boundary: Name
    vector: list[Quantity] = Field(min_length=2, max_length=3)  # Pa


class Mechanics(_Strict):
    supports: list[Support] = Field(min_length=1)
    tractions: list[Traction] = Field(default_factory=list)
    reference_temperature: Quantity | None = None  # dilatation nulle ; requis avec la chaleur
    plane: Literal["stress", "strain"] = "stress"


class Probe(_Strict):
    name: Name
    point: list[float] = Field(min_length=2, max_length=3)  # unité de la géométrie


class Threshold(_Strict):
    """Premier instant où la sonde passe sous (ou au-dessus de) ``value``."""

    probe: Name
    value: Quantity
    crossing: Literal["below", "above"] = "below"


class FemStudy(_Strict):
    kind: Literal["fem"] = "fem"
    geometry: Geometry
    element_order: Literal[1, 2] = 1
    materials: list[Material] = Field(min_length=1)
    heat: Heat | None = None
    mechanics: Mechanics | None = None
    probes: list[Probe] = Field(default_factory=list)
    threshold: Threshold | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.heat is None and self.mechanics is None:
            raise ValueError("indiquer au moins une physique (chaleur et/ou mécanique)")
        g = self.geometry
        domains = {s.name for s in g.selections if s.kind == "domains"}
        boundaries = {s.name for s in g.selections if s.kind == "boundaries"}
        used_domains = [m.domains for m in self.materials]
        if self.heat:
            used_domains += [i.domains for i in self.heat.initial]
        used_boundaries = [b.boundary for b in self.heat.boundaries] if self.heat else []
        if self.mechanics:
            used_boundaries += [s.boundary for s in self.mechanics.supports]
            used_boundaries += [t.boundary for t in self.mechanics.tractions]
            if any(len(t.vector) != g.dim for t in self.mechanics.tractions):
                raise ValueError(f"traction : {g.dim} composantes attendues")
            if self.heat and self.mechanics.reference_temperature is None:
                raise ValueError("thermomécanique : indiquer la température de référence")
        if bad := sorted(set(used_domains) - domains):
            raise ValueError(f"sélection(s) de domaines inconnue(s) : {bad}")
        if bad := sorted(set(used_boundaries) - boundaries):
            raise ValueError(f"sélection(s) de frontières inconnue(s) : {bad}")
        if any(len(p.point) != g.dim for p in self.probes):
            raise ValueError(f"sonde : {g.dim} coordonnées attendues")
        if self.threshold and self.threshold.probe not in {p.name for p in self.probes}:
            raise ValueError(f"seuil : sonde « {self.threshold.probe} » inconnue")
        if self.threshold and (self.heat is None or self.heat.horizon is None):
            raise ValueError("un seuil demande un régime transitoire")
        return self


@dataclass(frozen=True)
class FemResult:
    mesh: Mesh
    heat: HeatResult | None
    mechanics: ElasticResult | None
    outputs: dict[str, float]  # SI : K, m, Pa, s


def _si(q: Quantity, unit: str, what: str) -> float:
    try:
        return float(UNITS.Quantity(q.value, q.unit).to(unit).magnitude)
    except pint.errors.DimensionalityError as e:
        raise FemError(f"{what} : unité « {q.unit} » incompatible avec « {unit} »") from e


def _property(study: FemStudy, field: str, unit: str) -> dict[str, float]:
    out = {}
    for m in study.materials:
        q = getattr(m, field)
        if q is None:
            raise FemError(f"matériau « {m.domains} » : propriété « {field} » manquante")
        out[m.domains] = _si(q, unit, f"{m.domains}.{field}")
    return out


def simulate_fem(study: FemStudy, mesh_timeout_s: float = 120.0) -> FemResult:
    mesh = build_mesh(study.geometry, mesh_timeout_s)
    d = discretize(mesh, study.element_order)
    scale = float(UNITS.Quantity(1.0, study.geometry.unit).to("m").magnitude)
    probes = {p.name: [c * scale for c in p.point] for p in study.probes}
    outputs: dict[str, float] = {}
    heat = None
    if study.heat:
        h = study.heat
        by_kind = {
            k: [b for b in h.boundaries if b.kind == k]
            for k in ("temperature", "convection", "flux")
        }
        transient = h.horizon is not None and h.step is not None
        rho_cp = None
        if transient:
            rho = _property(study, "density", "kg/m**3")
            cp = _property(study, "heat_capacity", "J/(kg*K)")
            rho_cp = {k: rho[k] * cp[k] for k in rho}
        heat = solve_heat(
            d,
            HeatProblem(
                conductivity=_property(study, "conductivity", "W/(m*K)"),
                capacity=rho_cp,
                temperature={
                    b.boundary: _si(b.value, "K", b.boundary) for b in by_kind["temperature"]
                },
                convection={
                    b.boundary: (_si(b.h, "W/(m**2*K)", b.boundary), _si(b.value, "K", b.boundary))
                    for b in by_kind["convection"]
                    if b.h is not None
                },
                flux={b.boundary: _si(b.value, "W/m**2", b.boundary) for b in by_kind["flux"]},
                initial={i.domains: _si(i.value, "K", f"initial.{i.domains}") for i in h.initial},
                t_end=_si(h.horizon, "s", "horizon") if h.horizon else 0.0,
                dt=_si(h.step, "s", "pas de temps") if h.step else 0.0,
                probes=probes,
            ),
        )
        vertices = heat.at_vertices()
        outputs |= {"T_min": float(vertices.min()), "T_max": float(vertices.max())}
        if study.threshold:
            th = study.threshold
            level = _si(th.value, "K", "seuil")
            series = heat.probes[th.probe]
            hit = series < level if th.crossing == "below" else series > level
            outputs["t_threshold"] = float(heat.time_s[np.argmax(hit)]) if hit.any() else math.nan
    mechanics = None
    if study.mechanics:
        m = study.mechanics
        mechanics = solve_elasticity(
            d,
            ElasticProblem(
                young=_property(study, "young", "Pa"),
                poisson=_property(study, "poisson", "dimensionless"),
                fixed={s.boundary: s.components for s in m.supports},
                traction={
                    t.boundary: [_si(c, "Pa", t.boundary) for c in t.vector] for t in m.tractions
                },
                expansion=_property(study, "expansion", "1/K") if heat else {},
                temperature=heat,
                reference_temperature=(
                    _si(m.reference_temperature, "K", "température de référence")
                    if m.reference_temperature
                    else 0.0
                ),
                plane=m.plane,
            ),
        )
        outputs |= {
            "displacement_max": float(np.linalg.norm(mechanics.displacement, axis=1).max()),
            "von_mises_max": float(mechanics.von_mises.max()),
        }
    return FemResult(mesh, heat, mechanics, outputs)
