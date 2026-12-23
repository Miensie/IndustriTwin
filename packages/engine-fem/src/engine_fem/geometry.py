"""Géométrie 2D/3D et maillage (docs/v2 F17, F18).

La géométrie se décrit comme dans COMSOL : primitives, opérations booléennes, fragmentation pour
des interfaces conformes, sélections nommées. Gmsh (GPL) construit et maille dans un processus
séparé (engine_fem.gmsh_runner) ; ce module n'importe jamais gmsh.
"""

import json
import math
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal, Self

import meshio
import numpy as np
import numpy.typing as npt
import pint
from pydantic import BaseModel, ConfigDict, Field, model_validator

UNITS = pint.UnitRegistry()
MAX_SHAPES = 200
MAX_STEP_BYTES = 20 * 1024 * 1024
MAX_ELEMENTS = 2_000_000
Name = Annotated[str, Field(pattern=r"^[A-Za-z_][\w-]{0,63}$")]
Positive = Annotated[float, Field(gt=0, allow_inf_nan=False)]
Coord = Annotated[float, Field(allow_inf_nan=False)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Rectangle(_Strict):
    kind: Literal["rectangle"] = "rectangle"
    id: Name
    x: Coord
    y: Coord
    width: Positive
    height: Positive


class Disk(_Strict):
    kind: Literal["disk"] = "disk"
    id: Name
    x: Coord
    y: Coord
    radius: Positive


class Box(_Strict):
    kind: Literal["box"] = "box"
    id: Name
    x: Coord
    y: Coord
    z: Coord
    dx: Positive
    dy: Positive
    dz: Positive


class Cylinder(_Strict):
    """Axe de (x, y, z) à (x, y, z) + axis ; la longueur de l'axe est la hauteur."""

    kind: Literal["cylinder"] = "cylinder"
    id: Name
    x: Coord
    y: Coord
    z: Coord
    axis: tuple[Coord, Coord, Coord]
    radius: Positive


class Sphere(_Strict):
    kind: Literal["sphere"] = "sphere"
    id: Name
    x: Coord
    y: Coord
    z: Coord
    radius: Positive


class StepImport(_Strict):
    """Fichier STEP (texte ISO 10303-21), dans l'unité de la géométrie."""

    kind: Literal["step"] = "step"
    id: Name
    content: str = Field(max_length=MAX_STEP_BYTES)


Shape = Annotated[
    Rectangle | Disk | Box | Cylinder | Sphere | StepImport, Field(discriminator="kind")
]
_DIM = {"rectangle": 2, "disk": 2, "box": 3, "cylinder": 3, "sphere": 3}


class Operation(_Strict):
    """``cut``, ``union``, ``intersect`` : le résultat prend le nom ``id`` et remplace les
    opérandes. ``fragment`` : chaque opérande garde son nom, mais tous partagent leurs
    interfaces (maillage conforme) ; ``id`` est alors ignoré."""

    kind: Literal["cut", "union", "intersect", "fragment"]
    id: Name
    target: list[Name] = Field(min_length=1)
    tools: list[Name] = Field(min_length=1)


BBox = tuple[Coord, Coord, Coord, Coord, Coord, Coord]  # xmin, ymin, zmin, xmax, ymax, zmax


class Domains(_Strict):
    kind: Literal["domains"] = "domains"
    name: Name
    shapes: list[Name] = Field(min_length=1)


class Boundaries(_Strict):
    """Frontières de ``of`` (toutes, interfaces comprises), sinon bord extérieur de la pièce ;
    restreintes à celles contenues dans ``box`` ; privées des sélections de frontières
    ``exclude`` définies avant (« toutes les frontières sauf », comme dans COMSOL)."""

    kind: Literal["boundaries"] = "boundaries"
    name: Name
    of: list[Name] | None = None
    box: BBox | None = None
    exclude: list[Name] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.of is None and self.box is None and not self.exclude:
            raise ValueError(f"sélection « {self.name} » : indiquer « of », « box » ou « exclude »")
        return self


Selection = Annotated[Domains | Boundaries, Field(discriminator="kind")]


class Refinement(_Strict):
    box: BBox
    size: Positive


class MeshSettings(_Strict):
    size_max: Positive
    size_min: Positive | None = None
    order: Literal[1, 2] = 1
    refinements: list[Refinement] = Field(default_factory=list, max_length=20)


class Geometry(_Strict):
    dim: Literal[2, 3]
    unit: str = "m"
    shapes: list[Shape] = Field(min_length=1, max_length=MAX_SHAPES)
    operations: list[Operation] = Field(default_factory=list, max_length=MAX_SHAPES)
    selections: list[Selection] = Field(default_factory=list, max_length=100)
    mesh: MeshSettings

    @model_validator(mode="after")
    def _check(self) -> Self:
        try:
            if UNITS.Unit(self.unit).dimensionality != UNITS.Unit("m").dimensionality:
                raise ValueError(f"unité « {self.unit} » : une longueur est attendue")
        except (pint.errors.UndefinedUnitError, AssertionError) as e:
            raise ValueError(f"unité inconnue : « {self.unit} »") from e
        alive: set[str] = set()
        for s in self.shapes:
            if s.id in alive:
                raise ValueError(f"forme « {s.id} » définie deux fois")
            if s.kind != "step" and _DIM[s.kind] != self.dim:
                raise ValueError(f"forme « {s.id} » ({s.kind}) dans une géométrie {self.dim}D")
            alive.add(s.id)
        for op in self.operations:
            used = [*op.target, *op.tools]
            if missing := [n for n in used if n not in alive]:
                raise ValueError(f"opération « {op.id} » : forme(s) inconnue(s) {missing}")
            if len(set(used)) != len(used):
                raise ValueError(f"opération « {op.id} » : une forme apparaît deux fois")
            if op.kind != "fragment":
                alive -= set(used)
                if op.id in alive:
                    raise ValueError(f"opération « {op.id} » : nom déjà utilisé")
                alive.add(op.id)
        names: set[str] = set()
        boundaries: set[str] = set()
        for sel in self.selections:
            if sel.name in names:
                raise ValueError(f"sélection « {sel.name} » définie deux fois")
            names.add(sel.name)
            refs = sel.shapes if isinstance(sel, Domains) else sel.of or []
            if missing := [n for n in refs if n not in alive]:
                raise ValueError(f"sélection « {sel.name} » : forme(s) inconnue(s) {missing}")
            if isinstance(sel, Boundaries) and (
                bad := [n for n in sel.exclude if n not in boundaries]
            ):
                raise ValueError(
                    f"sélection « {sel.name} » : exclusion(s) inconnue(s) ou définie(s) après {bad}"
                )
            if isinstance(sel, Boundaries):
                boundaries.add(sel.name)
        return self


class MeshError(ValueError):
    """Géométrie impossible à construire ou à mailler ; le message s'adresse à l'utilisateur."""


@dataclass(frozen=True)
class Mesh:
    """Maillage en mètres. ``cells`` : connectivité des éléments du domaine (triangles ou
    tétraèdres, ordre 1 ou 2). ``domains`` : indices des éléments de chaque sélection de domaines.
    ``boundaries`` : connectivité des facettes de chaque sélection de frontières."""

    dim: int
    order: int
    points: npt.NDArray[np.float64]  # (n, dim)
    cells: npt.NDArray[np.int64]
    domains: dict[str, npt.NDArray[np.int64]]
    boundaries: dict[str, npt.NDArray[np.int64]]
    measures: dict[str, float]  # mesures géométriques exactes (CAO), en m², m³ ou m
    quality_min: float  # SICN : 1 parfait, ≤ 0 élément retourné
    quality_mean: float


ALL = "_all"  # sélection automatique : tout le domaine


def build_mesh(geometry: Geometry, timeout_s: float = 120.0) -> Mesh:
    with tempfile.TemporaryDirectory(prefix="matprocess-mesh-") as tmp:
        out = Path(tmp) / "mesh.msh"
        try:
            proc = subprocess.run(  # noqa: S603  # interpréteur courant, module fixe, aucun shell
                [sys.executable, "-m", "engine_fem.gmsh_runner", str(out)],
                input=geometry.model_dump_json(),
                capture_output=True,
                text=True,
                timeout=timeout_s,
                check=False,
            )
        except subprocess.TimeoutExpired as e:
            raise MeshError(f"maillage interrompu après {timeout_s:g} s") from e
        if proc.returncode != 0:
            # Message prévu (sortie standard), sinon la dernière ligne de l'erreur du processus :
            # bibliothèque système absente, plantage du mailleur…
            message = proc.stdout.strip() or proc.stderr.strip()
            raise MeshError(
                message.splitlines()[-1] if message else "le mailleur s'est arrêté sans message"
            )
        report = json.loads(proc.stdout)
        msh = meshio.read(out)
    scale = float(UNITS.Quantity(1.0, geometry.unit).to("m").magnitude)
    dim = geometry.dim
    element = {(2, 1): "triangle", (2, 2): "triangle6", (3, 1): "tetra", (3, 2): "tetra10"}
    facet = {(2, 1): "line", (2, 2): "line3", (3, 1): "triangle", (3, 2): "triangle6"}
    cell_type = element[dim, geometry.mesh.order]
    facet_type = facet[dim, geometry.mesh.order]
    # Tous les éléments du domaine viennent de la sélection automatique « _all ».
    blocks = [i for i, b in enumerate(msh.cells) if b.type == cell_type]
    sets = msh.cell_sets
    cells = np.vstack([msh.cells[i].data for i in blocks])
    offsets = np.cumsum([0, *(len(msh.cells[i].data) for i in blocks)])
    # Index global de chaque élément du domaine dans ``cells``.
    position = {b: off for b, off in zip(blocks, offsets, strict=False)}
    domains = {}
    boundaries = {}
    for sel in geometry.selections:
        idx = sets[sel.name]
        if isinstance(sel, Domains):
            domains[sel.name] = np.concatenate(
                [position[b] + np.asarray(idx[b]) for b in blocks if len(idx[b])]
            ).astype(np.int64)
        else:
            boundaries[sel.name] = np.vstack(
                [
                    msh.cells[b].data[idx[b]]
                    for b, c in enumerate(msh.cells)
                    if c.type == facet_type and len(idx[b])
                ]
            ).astype(np.int64)
    used = np.unique(cells)
    if used.size != len(msh.points):  # nœuds isolés (points de construction) : renumérotés
        remap = np.full(len(msh.points), -1, dtype=np.int64)
        remap[used] = np.arange(used.size)
        cells = remap[cells]
        boundaries = {k: remap[v] for k, v in boundaries.items()}
        points = msh.points[used]
    else:
        points = msh.points
    return Mesh(
        dim=dim,
        order=geometry.mesh.order,
        points=np.ascontiguousarray(points[:, :dim] * scale),
        cells=cells.astype(np.int64),
        domains=domains,
        boundaries=boundaries,
        measures={k: v * scale ** report["measure_dims"][k] for k, v in report["measures"].items()},
        quality_min=report["quality_min"],
        quality_mean=report["quality_mean"],
    )


def element_measures(mesh: Mesh) -> npt.NDArray[np.float64]:
    """Aire (2D) ou volume (3D) de chaque élément, par ses sommets (exact pour l'ordre 1)."""
    p = mesh.points[mesh.cells[:, : mesh.dim + 1]]
    edges = p[:, 1:] - p[:, :1]
    return np.asarray(np.abs(np.linalg.det(edges)) / math.factorial(mesh.dim), dtype=np.float64)
