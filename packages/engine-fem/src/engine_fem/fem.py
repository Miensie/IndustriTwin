"""Physiques par éléments finis (scikit-fem) sur un maillage de engine_fem.geometry (docs/v2 F19).

Chaleur stationnaire ou transitoire (diffusion : même équation, capacité 1), élasticité linéaire
2D (contraintes ou déformations planes) et 3D, avec dilatation thermique (couplage séquentiel).
Coefficients constants par domaine ; unités SI. Formes faibles du cours, §12.2 à §12.4.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal

import numpy as np
import numpy.typing as npt
import scipy.sparse as sp
import scipy.sparse.linalg as spla
from skfem import (
    Basis,
    BilinearForm,
    ElementTetP1,
    ElementTetP2,
    ElementTriP1,
    ElementTriP2,
    ElementVector,
    FacetBasis,
    LinearForm,
    MeshTet,
    MeshTri,
    condense,
    solve,
)
from skfem.helpers import div, dot, grad, sym_grad, trace

from engine_fem.geometry import Mesh

FloatArray = npt.NDArray[np.float64]
IntArray = npt.NDArray[np.int64]


class FemError(ValueError):
    """Problème mal posé ; le message s'adresse à l'utilisateur."""


@dataclass(frozen=True)
class Discretization:
    mesh: Mesh
    skmesh: MeshTri | MeshTet
    order: int

    def element(self) -> object:
        table = {
            (2, 1): ElementTriP1,
            (2, 2): ElementTriP2,
            (3, 1): ElementTetP1,
            (3, 2): ElementTetP2,
        }
        return table[self.mesh.dim, self.order]()

    def basis(self, vector: bool = False) -> Basis:
        e = self.element()
        return Basis(self.skmesh, ElementVector(e) if vector else e)

    def per_element(self, values: Mapping[str, float], what: str) -> FloatArray:
        """Valeur par élément à partir de valeurs par sélection de domaines ; tout élément doit
        être couvert. Une sélection citée plus tard l'emporte sur les précédentes."""
        out = np.full(len(self.mesh.cells), np.nan)
        for name, v in values.items():
            if name not in self.mesh.domains:
                raise FemError(f"{what} : sélection de domaines « {name} » inconnue")
            out[self.mesh.domains[name]] = v
        if np.isnan(out).any():
            raise FemError(f"{what} : des éléments n'ont pas de valeur (domaine non couvert)")
        return out

    def facets(self, name: str) -> IntArray:
        if name not in self.mesh.boundaries:
            raise FemError(f"sélection de frontières « {name} » inconnue")
        conn = np.sort(self.mesh.boundaries[name][:, : self.mesh.dim], axis=1)
        known = np.sort(self.skmesh.facets.T, axis=1)
        index = {tuple(f): i for i, f in enumerate(known)}
        return np.array([index[tuple(f)] for f in conn], dtype=np.int64)


def discretize(mesh: Mesh, order: Literal[1, 2] = 1) -> Discretization:
    """Éléments de Lagrange P1 ou P2 sur un maillage géométrique d'ordre 1."""
    if mesh.order != 1:
        raise FemError(
            "les éléments finis demandent un maillage géométrique d'ordre 1 "
            "(choisir des éléments P2 pour la précision)"
        )
    cls = MeshTri if mesh.dim == 2 else MeshTet
    skmesh = cls(np.ascontiguousarray(mesh.points.T), np.ascontiguousarray(mesh.cells.T))
    return Discretization(mesh, skmesh, order)


def _at_quadrature(basis: Basis, per_element: FloatArray) -> FloatArray:
    return np.repeat(per_element[:, None], basis.X.shape[1], axis=1)


@BilinearForm
def _conduction(u, v, w):  # type: ignore[no-untyped-def]
    return w.k * dot(grad(u), grad(v))


@BilinearForm
def _mass(u, v, w):  # type: ignore[no-untyped-def]
    return w.c * u * v


@LinearForm
def _load(v, w):  # type: ignore[no-untyped-def]
    return w.f * v


@BilinearForm
def _robin(u, v, w):  # type: ignore[no-untyped-def]
    return w.h * u * v


@LinearForm
def _robin_rhs(v, w):  # type: ignore[no-untyped-def]
    return w.h * w.t_ext * v


@LinearForm
def _flux(v, w):  # type: ignore[no-untyped-def]
    return w.q * v


@dataclass(frozen=True)
class HeatProblem:
    """-div(k grad T) + c dT/dt = f. Frontières non citées : isolées (flux nul).

    ``temperature`` : valeur imposée ; ``convection`` : (h, T extérieure), flux h (T_ext - T) ;
    ``flux`` : flux entrant imposé. ``capacity`` (rho·cp, ou 1 pour la diffusion) absente :
    régime stationnaire. ``initial`` : par domaine, une sélection citée plus tard l'emporte aux
    nœuds communs (la pièce chaude sur le moule froid, à leur interface)."""

    conductivity: Mapping[str, float]
    capacity: Mapping[str, float] | None = None
    source: Mapping[str, float] = field(default_factory=dict)
    temperature: Mapping[str, float] = field(default_factory=dict)
    convection: Mapping[str, tuple[float, float]] = field(default_factory=dict)
    flux: Mapping[str, float] = field(default_factory=dict)
    initial: Mapping[str, float] = field(default_factory=dict)
    t_end: float = 0.0
    dt: float = 0.0
    probes: Mapping[str, Sequence[float]] = field(default_factory=dict)
    snapshots: Sequence[float] = ()


@dataclass(frozen=True)
class HeatResult:
    basis: Basis
    values: FloatArray  # degrés de liberté de l'état final
    time_s: FloatArray  # [0] en stationnaire
    probes: dict[str, FloatArray]
    snapshots: dict[float, FloatArray]  # instants demandés -> degrés de liberté

    def at_vertices(self, dofs: FloatArray | None = None) -> FloatArray:
        v = self.values if dofs is None else dofs
        return np.asarray(v[self.basis.nodal_dofs[0]], dtype=np.float64)


def solve_heat(d: Discretization, p: HeatProblem) -> HeatResult:
    basis = d.basis()
    k = d.per_element(p.conductivity, "conductivité")
    if (k <= 0).any():
        raise FemError("la conductivité doit être strictement positive")
    K = _conduction.assemble(basis, k=_at_quadrature(basis, k))
    f = (
        _load.assemble(
            basis,
            f=_at_quadrature(
                basis, d.per_element({**dict.fromkeys(d.mesh.domains, 0.0), **p.source}, "source")
            ),
        )
        if p.source
        else np.zeros(basis.N)
    )
    R = sp.csr_matrix((basis.N, basis.N))
    for name, (h, t_ext) in p.convection.items():
        fb = FacetBasis(d.skmesh, d.element(), facets=d.facets(name))
        R = R + _robin.assemble(fb, h=h)
        f = f + _robin_rhs.assemble(fb, h=h, t_ext=t_ext)
    for name, q in p.flux.items():
        f = f + _flux.assemble(FacetBasis(d.skmesh, d.element(), facets=d.facets(name)), q=q)
    fixed = np.zeros(0, dtype=np.int64)
    x = np.zeros(basis.N)
    for name, t in p.temperature.items():
        dofs = basis.get_dofs(d.facets(name)).all()
        x[dofs] = t
        fixed = np.union1d(fixed, dofs)
    if not fixed.size and not p.convection and p.capacity is None:
        raise FemError(
            "régime stationnaire sans température ni convection imposée : "
            "la température n'est définie qu'à une constante près"
        )
    probe = {
        n: basis.probes(np.asarray(pt, dtype=np.float64)[:, None]) for n, pt in p.probes.items()
    }
    if p.capacity is None:
        T = np.asarray(solve(*condense(K + R, f, x=x, D=fixed)), dtype=np.float64)
        return HeatResult(basis, T, np.zeros(1), {n: (P @ T).ravel() for n, P in probe.items()}, {})

    if not (p.dt > 0 and p.t_end > 0):
        raise FemError("régime transitoire : indiquer un horizon et un pas de temps positifs")
    steps = round(p.t_end / p.dt)
    if steps > 100_000:
        raise FemError("plus de 100 000 pas de temps : augmenter le pas")
    c = d.per_element(p.capacity, "capacité")
    M = _mass.assemble(basis, c=_at_quadrature(basis, c))
    T = np.zeros(basis.N)
    for name, t0 in p.initial.items():
        if name not in d.mesh.domains:
            raise FemError(f"état initial : sélection de domaines « {name} » inconnue")
        dofs = np.unique(basis.element_dofs[:, d.mesh.domains[name]])
        T[dofs] = t0
    T[fixed] = x[fixed]
    free = np.setdiff1d(np.arange(basis.N), fixed)
    A = (M / p.dt + K + R).tocsr()
    lu = spla.splu(A[free][:, free].tocsc())  # matrices constantes : une seule factorisation
    coupling = A[free][:, fixed] @ x[fixed]
    times = p.dt * np.arange(steps + 1, dtype=np.float64)
    history = {n: [float((P @ T)[0])] for n, P in probe.items()}
    wanted = {float(t): round(t / p.dt) for t in p.snapshots}
    snaps = {t: T.copy() for t, i in wanted.items() if i == 0}
    for i in range(1, steps + 1):
        T[free] = lu.solve((M @ T / p.dt + f)[free] - coupling)
        for n, P in probe.items():
            history[n].append(float((P @ T)[0]))
        snaps.update({t: T.copy() for t, j in wanted.items() if j == i})
    return HeatResult(basis, T, times, {n: np.array(v) for n, v in history.items()}, snaps)


@BilinearForm
def _elastic(u, v, w):  # type: ignore[no-untyped-def]
    eu, ev = sym_grad(u), sym_grad(v)
    return w.lam * trace(eu) * trace(ev) + 2 * w.mu * (eu * ev).sum(axis=(0, 1))


@LinearForm
def _thermal(v, w):  # type: ignore[no-untyped-def]
    return w.beta * w.dT * div(v)


@dataclass(frozen=True)
class ElasticProblem:
    """Élasticité linéaire. ``fixed`` : composantes bloquées (« x », « y », « z ») par frontière ;
    ``traction`` : vecteur contrainte appliqué (Pa) ; frontières non citées : libres.
    Dilatation : ``expansion`` (alpha par domaine) et ``temperature`` (champ de solve_heat, même
    ordre d'éléments) par rapport à ``reference_temperature``."""

    young: Mapping[str, float]
    poisson: Mapping[str, float]
    fixed: Mapping[str, Sequence[Literal["x", "y", "z"]]]
    traction: Mapping[str, Sequence[float]] = field(default_factory=dict)
    expansion: Mapping[str, float] = field(default_factory=dict)
    temperature: HeatResult | None = None
    reference_temperature: float = 0.0
    plane: Literal["stress", "strain"] = "stress"  # 2D uniquement


@dataclass(frozen=True)
class ElasticResult:
    basis: Basis
    values: FloatArray
    displacement: FloatArray  # (n sommets, dim), m
    stress: FloatArray  # (n éléments, 3, 3), Pa, moyenne sur l'élément
    von_mises: FloatArray  # (n éléments,), Pa


def solve_elasticity(d: Discretization, p: ElasticProblem) -> ElasticResult:
    dim = d.mesh.dim
    E = d.per_element(p.young, "module d'Young")
    nu = d.per_element(p.poisson, "coefficient de Poisson")
    if (E <= 0).any() or (nu <= -1).any() or (nu >= 0.5).any():
        raise FemError("module d'Young > 0 et coefficient de Poisson dans ]-1 ; 0,5[ requis")
    lam = E * nu / ((1 + nu) * (1 - 2 * nu))
    mu = E / (2 * (1 + nu))
    plane_stress = dim == 2 and p.plane == "stress"
    lam_eff = 2 * lam * mu / (lam + 2 * mu) if plane_stress else lam
    basis = d.basis(vector=True)
    K = _elastic.assemble(basis, lam=_at_quadrature(basis, lam_eff), mu=_at_quadrature(basis, mu))
    F = np.zeros(basis.N)
    for name, t in p.traction.items():
        if len(t) != dim:
            raise FemError(f"traction « {name} » : {dim} composantes attendues")
        fb = FacetBasis(d.skmesh, ElementVector(d.element()), facets=d.facets(name))
        F += LinearForm(lambda v, w, t=t: sum(t[i] * v[i] for i in range(dim))).assemble(fb)
    beta = np.zeros(len(d.mesh.cells))
    dT_el = np.zeros(len(d.mesh.cells))
    if p.expansion:
        if p.temperature is None:
            raise FemError("dilatation thermique sans champ de température")
        alpha = d.per_element({**dict.fromkeys(d.mesh.domains, 0.0), **p.expansion}, "dilatation")
        beta = E * alpha / (1 - nu) if plane_stress else E * alpha / (1 - 2 * nu)
        scalar = p.temperature.basis
        dT = scalar.interpolate(p.temperature.values - p.reference_temperature)
        F += _thermal.assemble(basis, beta=_at_quadrature(basis, beta), dT=dT)
        dT_el = np.asarray(dT.value.mean(axis=1))
    blocked = []
    axes = "xyz"[:dim]
    for name, comps in p.fixed.items():
        dofs = basis.get_dofs(d.facets(name))
        for c in comps:
            if c not in axes:
                raise FemError(f"blocage « {name} » : composante « {c} » hors du plan")
            blocked.append(dofs.nodal[f"u^{axes.index(c) + 1}"])
            if f"u^{axes.index(c) + 1}" in dofs.facet:
                blocked.append(dofs.facet[f"u^{axes.index(c) + 1}"])
            if f"u^{axes.index(c) + 1}" in dofs.edge:
                blocked.append(dofs.edge[f"u^{axes.index(c) + 1}"])
    if not blocked:
        raise FemError("aucun blocage : la pièce peut se déplacer librement")
    D = np.unique(np.concatenate(blocked))
    U = np.asarray(solve(*condense(K, F, D=D)), dtype=np.float64)
    if not np.isfinite(U).all():
        raise FemError("système singulier : bloquer suffisamment de composantes")
    G = basis.interpolate(U).grad.mean(axis=-1)  # (dim, dim, n éléments)
    eps = 0.5 * (G + G.transpose(1, 0, 2))
    tr = np.trace(eps)
    sigma = np.zeros((len(d.mesh.cells), 3, 3))
    for i in range(dim):
        for j in range(dim):
            sigma[:, i, j] = 2 * mu * eps[i, j]
        sigma[:, i, i] += lam_eff * tr - beta * dT_el
    if dim == 2 and not plane_stress:  # déformations planes : sigmazz = λ tr ε - β Delta T
        sigma[:, 2, 2] = lam * tr - beta * dT_el
    dev = sigma - np.trace(sigma, axis1=1, axis2=2)[:, None, None] / 3 * np.eye(3)
    vm = np.sqrt(1.5 * np.einsum("eij,eij->e", dev, dev))
    disp = U[basis.nodal_dofs].T
    return ElasticResult(basis, U, np.asarray(disp, dtype=np.float64), sigma, vm)
