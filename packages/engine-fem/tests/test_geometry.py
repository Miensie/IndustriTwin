"""Géométrie et maillage : mesures contre les valeurs analytiques (cours §12.3, §12.4)."""

import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from engine_fem.geometry import ALL, Geometry, Mesh, MeshError, build_mesh, element_measures
from pydantic import ValidationError

R_CANAL = 0.004
MOULE: dict[str, Any] = {
    "dim": 2,
    "shapes": [
        {"kind": "rectangle", "id": "bloc", "x": 0, "y": 0, "width": 0.100, "height": 0.060},
        {
            "kind": "rectangle",
            "id": "piece",
            "x": 0.020,
            "y": 0.028,
            "width": 0.060,
            "height": 0.004,
        },
        *(
            {"kind": "disk", "id": f"c{i}", "x": x, "y": y, "radius": R_CANAL}
            for i, (x, y) in enumerate(
                (x, y) for x in (0.030, 0.050, 0.070) for y in (0.012, 0.048)
            )
        ),
    ],
    "operations": [
        {"kind": "cut", "id": "moule", "target": ["bloc"], "tools": [f"c{i}" for i in range(6)]},
        {"kind": "fragment", "id": "assemblage", "target": ["moule"], "tools": ["piece"]},
    ],
    "selections": [
        {"kind": "domains", "name": "acier", "shapes": ["moule"]},
        {"kind": "domains", "name": "polymere", "shapes": ["piece"]},
        {"kind": "boundaries", "name": "interface", "of": ["piece"]},
        # Bords des canaux : contenus dans la bande des canaux, hors du bord extérieur.
        {"kind": "boundaries", "name": "canaux_bas", "box": [0.02, 0.007, -1, 0.08, 0.017, 1]},
        {"kind": "boundaries", "name": "canaux_haut", "box": [0.02, 0.043, -1, 0.08, 0.053, 1]},
    ],
    "mesh": {
        "size_max": 0.003,
        "refinements": [{"box": [0.018, 0.024, -1, 0.082, 0.036, 1], "size": 0.0006}],
    },
}

PATTE: dict[str, Any] = {
    "dim": 3,
    "shapes": [
        {
            "kind": "box",
            "id": "plaque",
            "x": 0,
            "y": 0,
            "z": 0,
            "dx": 0.100,
            "dy": 0.040,
            "dz": 0.010,
        },
        {
            "kind": "cylinder",
            "id": "trou",
            "x": 0.070,
            "y": 0.020,
            "z": -0.001,
            "axis": [0, 0, 0.012],
            "radius": 0.008,
        },
    ],
    "operations": [{"kind": "cut", "id": "patte", "target": ["plaque"], "tools": ["trou"]}],
    "selections": [
        {"kind": "boundaries", "name": "encastrement", "box": [-1e-6, -1, -1, 1e-6, 1, 1]},
        {
            "kind": "boundaries",
            "name": "trou",
            "of": ["patte"],
            "box": [0.0615, 0.0115, -1e-6, 0.0785, 0.0285, 0.010001],
        },
    ],
    "mesh": {"size_max": 0.0022, "size_min": 0.0010},
}


def with_(base: dict[str, Any], **changes: Any) -> Geometry:
    return Geometry.model_validate(base | changes)


@pytest.fixture(scope="module")
def moule() -> Mesh:
    return build_mesh(Geometry.model_validate(MOULE))


@pytest.fixture(scope="module")
def patte() -> Mesh:
    return build_mesh(Geometry.model_validate(PATTE))


def test_mould_areas_match_the_drawing(moule: Mesh) -> None:
    piece = 0.060 * 0.004
    acier = 0.100 * 0.060 - piece - 6 * math.pi * R_CANAL**2
    assert moule.measures["polymere"] == pytest.approx(piece, rel=1e-12)
    assert moule.measures["acier"] == pytest.approx(acier, rel=1e-9)
    assert moule.measures["interface"] == pytest.approx(2 * (0.060 + 0.004), rel=1e-12)
    assert moule.measures["canaux_bas"] == pytest.approx(3 * 2 * math.pi * R_CANAL, rel=1e-9)
    area = element_measures(moule)
    assert area[moule.domains["polymere"]].sum() == pytest.approx(piece, rel=1e-12)
    # Canaux de 4 mm maillés à 3 mm : polygones d'environ 8 côtés, trous un peu trop petits.
    assert acier < area[moule.domains["acier"]].sum() < acier * 1.01
    assert len(moule.domains["acier"]) + len(moule.domains["polymere"]) == len(moule.cells)


def test_mould_interface_is_conforming(moule: Mesh) -> None:
    """Pièce et moule partagent les nœuds de l'interface (« Former une union » de COMSOL)."""
    interface = np.unique(moule.boundaries["interface"])
    steel = np.unique(moule.cells[moule.domains["acier"]])
    polymer = np.unique(moule.cells[moule.domains["polymere"]])
    assert np.isin(interface, steel).all() and np.isin(interface, polymer).all()


def test_mould_is_refined_in_the_part(moule: Mesh) -> None:
    area = element_measures(moule)
    assert area[moule.domains["polymere"]].mean() < area[moule.domains["acier"]].mean() / 5
    assert moule.quality_min > 0.3


def test_bracket_volume_and_faces(patte: Mesh) -> None:
    volume = 0.100 * 0.040 * 0.010 - math.pi * 0.008**2 * 0.010
    assert patte.measures[ALL] == pytest.approx(volume, rel=1e-9)
    assert patte.measures["encastrement"] == pytest.approx(0.040 * 0.010, rel=1e-12)
    assert patte.measures["trou"] == pytest.approx(2 * math.pi * 0.008 * 0.010, rel=1e-9)
    assert element_measures(patte).sum() == pytest.approx(volume, rel=5e-3)
    x0 = patte.points[np.unique(patte.boundaries["encastrement"]), 0]
    assert np.allclose(x0, 0.0)
    assert patte.quality_min > 0.1


def test_units_are_converted_to_metres() -> None:
    mm = with_(
        MOULE,
        unit="mm",
        shapes=[{"kind": "rectangle", "id": "bloc", "x": 0, "y": 0, "width": 100, "height": 60}],
        operations=[],
        selections=[],
        mesh={"size_max": 10},
    )
    mesh = build_mesh(mm)
    assert mesh.measures[ALL] == pytest.approx(6e-3, rel=1e-12)
    assert mesh.points.max(axis=0) == pytest.approx([0.1, 0.06])


def test_second_order_mesh_follows_curves_better() -> None:
    disk = {
        "dim": 2,
        "shapes": [{"kind": "disk", "id": "d", "x": 0, "y": 0, "radius": 1.0}],
        "mesh": {"size_max": 0.3},
    }
    errors = []
    for order in (1, 2):
        mesh = build_mesh(
            Geometry.model_validate(disk | {"mesh": {"size_max": 0.3, "order": order}})
        )
        assert mesh.cells.shape[1] == (3 if order == 1 else 6)
        # Aire d'un élément d'ordre 2 aux nœuds milieux : formule de quadrature exacte pour P2.
        p = mesh.points[mesh.cells]
        area = float(element_measures(mesh).sum()) if order == 1 else _p2_area(p)
        errors.append(abs(area - math.pi) / math.pi)
    assert errors[1] < errors[0] / 10


def _p2_area(p: np.ndarray) -> float:
    """Aire de triangles courbes P2 : intégrale du jacobien par quadrature d'ordre 2 (exacte)."""
    pts = [(1 / 6, 1 / 6), (2 / 3, 1 / 6), (1 / 6, 2 / 3)]
    total = 0.0
    for r, s in pts:
        dr = np.array([4 * r + 4 * s - 3, 4 * r - 1, 0, 4 - 8 * r - 4 * s, 4 * s, -4 * s])
        ds = np.array([4 * r + 4 * s - 3, 0, 4 * s - 1, -4 * r, 4 * r, 4 - 4 * r - 8 * s])
        jx, jy = np.einsum("k,eki->ei", dr, p), np.einsum("k,eki->ei", ds, p)
        total += float(np.abs(jx[:, 0] * jy[:, 1] - jx[:, 1] * jy[:, 0]).sum()) / 6
    return total


def test_step_import(tmp_path: Path) -> None:
    import gmsh  # uniquement pour fabriquer le fichier de référence du test

    gmsh.initialize()
    gmsh.option.setNumber("General.Terminal", 0)
    gmsh.model.occ.addBox(0, 0, 0, 2, 3, 4)
    gmsh.model.occ.synchronize()
    gmsh.write(str(tmp_path / "boite.step"))
    gmsh.finalize()
    geometry = Geometry.model_validate(
        {
            "dim": 3,
            "unit": "mm",
            "shapes": [
                {"kind": "step", "id": "cao", "content": (tmp_path / "boite.step").read_text()}
            ],
            "mesh": {"size_max": 1.0},
        }
    )
    assert build_mesh(geometry).measures[ALL] == pytest.approx(24e-9, rel=1e-9)


@pytest.mark.parametrize(
    ("changes", "match"),
    [
        (
            {"operations": [{"kind": "cut", "id": "x", "target": ["inconnu"], "tools": ["bloc"]}]},
            "inconnue",
        ),
        ({"shapes": [*MOULE["shapes"], MOULE["shapes"][0]]}, "deux fois"),
        ({"dim": 3}, "géométrie 3D"),
        ({"unit": "kg"}, "longueur"),
        ({"selections": [{"kind": "boundaries", "name": "vide"}]}, "of"),
        ({"selections": [{"kind": "domains", "name": "x", "shapes": ["bloc"]}]}, "inconnue"),
    ],
)
def test_inconsistent_geometries_are_refused(changes: dict[str, Any], match: str) -> None:
    with pytest.raises(ValidationError, match=match):
        with_(MOULE, **changes)


def test_empty_selection_and_oversized_mesh_are_refused() -> None:
    nothing = {"kind": "boundaries", "name": "loin", "box": [5, 5, 5, 6, 6, 6]}
    with pytest.raises(MeshError, match="aucune entité"):
        build_mesh(with_(MOULE, selections=[nothing]))
    with pytest.raises(MeshError, match="trop fin"):
        build_mesh(with_(MOULE, selections=[], mesh={"size_max": 1e-5}))
    with pytest.raises(MeshError, match="interrompu"):
        build_mesh(Geometry.model_validate(MOULE), timeout_s=0.01)


def test_mesher_crash_reports_its_cause(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mailleur qui ne démarre pas (bibliothèque système absente, comme en CI sans libGLU)."""
    monkeypatch.setattr("sys.executable", "/bin/sh")  # « sh -m … » échoue, message sur stderr
    with pytest.raises(MeshError, match=r"cannot open engine_fem\.gmsh_runner"):
        build_mesh(Geometry.model_validate(MOULE))
