"""Processus de maillage : python -m engine_fem.gmsh_runner SORTIE.msh < geometrie.json

Seul module qui importe gmsh (GPL-2.0+) : il tourne dans un processus séparé et ne communique
qu'en JSON (entrée standard, sortie standard) et par le fichier .msh écrit. En cas d'erreur, la
dernière ligne de la sortie standard est un message pour l'utilisateur et le code de sortie vaut 1.
"""

import json
import math
import sys
import tempfile
from pathlib import Path

import gmsh

from engine_fem.geometry import (
    ALL,
    MAX_ELEMENTS,
    Box,
    Cylinder,
    Disk,
    Domains,
    Geometry,
    Rectangle,
    Shape,
    Sphere,
)

Tags = list[tuple[int, int]]


def _shape(s: Shape, tmp: Path) -> Tags:
    o = gmsh.model.occ
    if isinstance(s, Rectangle):
        return [(2, o.addRectangle(s.x, s.y, 0, s.width, s.height))]
    if isinstance(s, Disk):
        return [(2, o.addDisk(s.x, s.y, 0, s.radius, s.radius))]
    if isinstance(s, Box):
        return [(3, o.addBox(s.x, s.y, s.z, s.dx, s.dy, s.dz))]
    if isinstance(s, Cylinder):
        return [(3, o.addCylinder(s.x, s.y, s.z, *s.axis, s.radius))]
    if isinstance(s, Sphere):
        return [(3, o.addSphere(s.x, s.y, s.z, s.radius))]
    path = tmp / "import.step"
    path.write_text(s.content)
    return list(o.importShapes(str(path)))


def _measure(dim: int, tags: list[int]) -> float:
    return float(sum(gmsh.model.occ.getMass(dim, t) for t in tags))


def run(geometry: Geometry, out: Path) -> dict[str, object]:
    occ = gmsh.model.occ
    dim = geometry.dim
    with tempfile.TemporaryDirectory() as tmp:
        shapes: dict[str, Tags] = {s.id: _shape(s, Path(tmp)) for s in geometry.shapes}
    for name, tags in shapes.items():
        if not tags or any(d != dim for d, _ in tags):
            raise ValueError(
                f"forme « {name} » : aucun {'volume' if dim == 3 else 'domaine'} de dimension {dim}"
            )
    for op in geometry.operations:
        target = [t for n in op.target for t in shapes[n]]
        tools = [t for n in op.tools for t in shapes[n]]
        if op.kind == "fragment":
            _, pieces = occ.fragment(target, tools)
            names = [*op.target, *op.tools]
            owners = [shapes[n] for n in names]
            # Chaque opérande d'entrée a sa propre liste de morceaux dans ``pieces``.
            flat = iter(pieces)
            for n, before in zip(names, owners, strict=True):
                shapes[n] = [t for _ in before for t in next(flat)]
            # Zone commune : elle appartient à l'opérande cité en dernier (la pièce dans le moule).
            for i, n in enumerate(names):
                later = {t for m in names[i + 1 :] for t in shapes[m]}
                shapes[n] = [t for t in dict.fromkeys(shapes[n]) if t not in later]
            continue
        apply = {"cut": occ.cut, "union": occ.fuse, "intersect": occ.intersect}[op.kind]
        result, _ = apply(target, tools)
        for n in [*op.target, *op.tools]:
            del shapes[n]
        if not result:
            raise ValueError(f"opération « {op.id} » : le résultat est vide")
        shapes[op.id] = list(result)
    occ.synchronize()

    everything = [t for _, t in gmsh.model.getEntities(dim)]
    measures = {ALL: _measure(dim, everything)}
    dims: dict[str, int] = {ALL: dim}
    gmsh.model.addPhysicalGroup(dim, everything, name=ALL)
    chosen: dict[str, set[int]] = {}
    for sel in geometry.selections:
        sdim = dim if isinstance(sel, Domains) else dim - 1
        if isinstance(sel, Domains):
            found = {t for n in sel.shapes for _, t in shapes[n]}
        else:
            found = {t for _, t in gmsh.model.getEntities(sdim)}
            if sel.of is None:  # bord extérieur de l'ensemble (sans les interfaces internes)
                outer = gmsh.model.getBoundary(
                    gmsh.model.getEntities(dim), combined=True, oriented=False
                )
                found &= {t for _, t in outer}
            else:
                solids = [(dim, t) for n in sel.of for _, t in shapes[n]]
                boundary = gmsh.model.getBoundary(solids, combined=False, oriented=False)
                found &= {t for _, t in boundary}
            if sel.box is not None:
                # La CAO élargit un peu les boîtes de ses entités : tolérance relative à la pièce.
                lo, hi = sel.box[:3], sel.box[3:]
                whole = gmsh.model.getBoundingBox(-1, -1)
                eps = 1e-6 * math.dist(whole[:3], whole[3:])
                box = [*(v - eps for v in lo), *(v + eps for v in hi)]
                found &= {t for _, t in gmsh.model.getEntitiesInBoundingBox(*box, sdim)}
            for other in sel.exclude:
                found -= chosen[other]
        if not found:
            raise ValueError(f"sélection « {sel.name} » : aucune entité trouvée")
        chosen[sel.name] = found
        gmsh.model.addPhysicalGroup(sdim, sorted(found), name=sel.name)
        measures[sel.name] = _measure(sdim, sorted(found))
        dims[sel.name] = sdim

    m = geometry.mesh
    size_min = m.size_min or min([m.size_max, *(r.size for r in m.refinements)])
    # Estimation du nombre d'éléments avant de mailler : un maillage démesuré est refusé.
    per_cell = 2.0 if dim == 2 else 6.0
    estimate = measures[ALL] / m.size_max**dim
    for r in m.refinements:
        extent = math.prod(r.box[i + 3] - r.box[i] for i in range(dim))
        estimate += min(extent, measures[ALL]) / r.size**dim
    if per_cell * estimate > MAX_ELEMENTS:
        raise ValueError(
            f"maillage trop fin : environ {per_cell * estimate:,.0f} éléments estimés "
            f"(maximum {MAX_ELEMENTS:,}). Augmentez la taille des éléments."
        )
    gmsh.option.setNumber("Mesh.MeshSizeMax", m.size_max)
    gmsh.option.setNumber("Mesh.MeshSizeMin", size_min)
    if m.refinements:
        fields = []
        for i, r in enumerate(m.refinements, start=1):
            gmsh.model.mesh.field.add("Box", i)
            for key, value in zip(
                ("XMin", "YMin", "ZMin", "XMax", "YMax", "ZMax"), r.box, strict=True
            ):
                gmsh.model.mesh.field.setNumber(i, key, value)
            gmsh.model.mesh.field.setNumber(i, "VIn", r.size)
            gmsh.model.mesh.field.setNumber(i, "VOut", m.size_max)
            fields.append(i)
        gmsh.model.mesh.field.add("Min", len(fields) + 1)
        gmsh.model.mesh.field.setNumbers(len(fields) + 1, "FieldsList", fields)
        gmsh.model.mesh.field.setAsBackgroundMesh(len(fields) + 1)
        gmsh.option.setNumber("Mesh.MeshSizeExtendFromBoundary", 0)
    gmsh.model.mesh.generate(dim)
    if m.order == 2:
        gmsh.model.mesh.setOrder(2)
    _, elements, _ = gmsh.model.mesh.getElements(dim)
    tags_all = [t for block in elements for t in block]
    quality = gmsh.model.mesh.getElementQualities(tags_all, "minSICN")
    gmsh.option.setNumber("Mesh.MshFileVersion", 4.1)
    gmsh.write(str(out))
    return {
        "measures": measures,
        "measure_dims": dims,
        "quality_min": float(min(quality)),
        "quality_mean": float(sum(quality) / len(quality)),
    }


def main() -> None:
    gmsh.initialize(interruptible=False)
    gmsh.option.setNumber("General.Terminal", 0)
    gmsh.option.setNumber("General.NumThreads", 1)
    try:
        geometry = Geometry.model_validate_json(sys.stdin.read())
        report = run(geometry, Path(sys.argv[1]))
    except Exception as e:  # tout échec devient un message lisible, jamais une trace
        print(str(e) or type(e).__name__)
        sys.exit(1)
    finally:
        gmsh.finalize()
    print(json.dumps(report))


if __name__ == "__main__":
    main()
