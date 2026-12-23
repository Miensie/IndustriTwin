"""Suite de vérification des éléments finis : solutions exactes, ordre de convergence, Kirsch."""

import math
from typing import Any, Literal

import numpy as np
import pytest
from engine_fem.fem import (
    ElasticProblem,
    FemError,
    HeatProblem,
    _at_quadrature,
    _conduction,
    discretize,
    solve_elasticity,
    solve_heat,
)
from engine_fem.geometry import Geometry, Mesh, build_mesh
from skfem import Functional, LinearForm, condense, solve


def square(size: float, selections: list[dict[str, Any]] | None = None) -> Mesh:
    return build_mesh(
        Geometry.model_validate(
            {
                "dim": 2,
                "shapes": [
                    {"kind": "rectangle", "id": "s", "x": 0, "y": 0, "width": 1, "height": 1}
                ],
                "selections": [
                    {"kind": "domains", "name": "tout", "shapes": ["s"]},
                    {"kind": "boundaries", "name": "bord", "of": ["s"]},
                    *(selections or []),
                ],
                "mesh": {"size_max": size},
            }
        )
    )


@Functional
def _l2(w):  # type: ignore[no-untyped-def]
    return (w.u - np.sin(np.pi * w.x[0]) * np.sin(np.pi * w.x[1])) ** 2


@pytest.mark.parametrize(("order", "expected"), [(1, 2.0), (2, 3.0)])
def test_manufactured_solution_converges_at_the_theoretical_order(
    order: int, expected: float
) -> None:
    """-Delta T = 2pi² sin(pix) sin(piy), T = 0 au bord : erreur L2 en h^(p+1)."""
    errors, sizes = [], [0.1, 0.05]
    for h in sizes:
        d = discretize(square(h), order)  # type: ignore[arg-type]
        b = d.basis()
        # Source non uniforme : assemblée ici ; le solveur générique prend des sources par domaine.
        f = LinearForm(
            lambda v, w: 2 * math.pi**2 * np.sin(np.pi * w.x[0]) * np.sin(np.pi * w.x[1]) * v
        )
        k = _conduction.assemble(b, k=_at_quadrature(b, np.ones(len(d.mesh.cells))))
        t = solve(*condense(k, f.assemble(b), D=b.get_dofs(d.facets("bord")).all()))
        errors.append(math.sqrt(_l2.assemble(b, u=b.interpolate(t))))
    observed = math.log(errors[0] / errors[1]) / math.log(sizes[0] / sizes[1])
    assert observed == pytest.approx(expected, abs=0.3)


def test_steady_wall_with_convection_is_exact() -> None:
    """Mur : T = 100 en x = 0, convection h(T - 20) en x = 1 : profil linéaire exact."""
    mesh = square(
        0.2,
        [
            {"kind": "boundaries", "name": "gauche", "box": [-1e-9, -1, -1, 1e-9, 2, 1]},
            {"kind": "boundaries", "name": "droite", "box": [1 - 1e-9, -1, -1, 1 + 1e-9, 2, 1]},
        ],
    )
    k, h = 2.0, 5.0
    r = solve_heat(
        discretize(mesh),
        HeatProblem(
            conductivity={"tout": k},
            temperature={"gauche": 100.0},
            convection={"droite": (h, 20.0)},
        ),
    )
    t_right = (k * 100.0 + h * 20.0) / (k + h)  # continuité du flux en x = 1
    x = mesh.points[:, 0]
    np.testing.assert_allclose(r.at_vertices(), 100.0 + (t_right - 100.0) * x, atol=1e-9)


def test_transient_slab_matches_the_fourier_series() -> None:
    """Plaque à 0, faces à 1 en x = 0 et x = 1, isolée en y : série de Fourier exacte."""
    mesh = square(
        0.04,
        [
            {"kind": "boundaries", "name": "faces", "box": [-1e-9, -1, -1, 1e-9, 2, 1]},
            {"kind": "boundaries", "name": "face2", "box": [1 - 1e-9, -1, -1, 1 + 1e-9, 2, 1]},
        ],
    )
    r = solve_heat(
        discretize(mesh, 2),
        HeatProblem(
            conductivity={"tout": 1.0},
            capacity={"tout": 1.0},
            temperature={"faces": 1.0, "face2": 1.0},
            initial={"tout": 0.0},
            t_end=0.05,
            dt=1e-4,
            probes={"centre": (0.5, 0.5)},
        ),
    )
    exact = 1 - sum(
        4 / (math.pi * n) * math.sin(n * math.pi / 2) * math.exp(-((n * math.pi) ** 2) * 0.05)
        for n in range(1, 200, 2)
    )
    assert r.probes["centre"][-1] == pytest.approx(exact, abs=2e-3)


def bar(size: float) -> Mesh:
    return build_mesh(
        Geometry.model_validate(
            {
                "dim": 3,
                "shapes": [
                    {
                        "kind": "box",
                        "id": "b",
                        "x": 0,
                        "y": 0,
                        "z": 0,
                        "dx": 1,
                        "dy": 0.2,
                        "dz": 0.1,
                    }
                ],
                "selections": [
                    {"kind": "domains", "name": "tout", "shapes": ["b"]},
                    *(
                        {"kind": "boundaries", "name": f"{a}0", "box": box}
                        for a, box in (
                            ("x", [-1e-9, -1, -1, 1e-9, 2, 2]),
                            ("y", [-1, -1e-9, -1, 2, 1e-9, 2]),
                            ("z", [-1, -1, -1e-9, 2, 2, 1e-9]),
                        )
                    ),
                    {"kind": "boundaries", "name": "x1", "box": [1 - 1e-9, -1, -1, 1 + 1e-9, 2, 2]},
                ],
                "mesh": {"size_max": size},
            }
        )
    )


def test_uniaxial_bar_is_exact() -> None:
    """Barre en traction sigma, symétries bloquées : u = sigma x / E, contraction latérale nu."""
    E, nu, s = 2e9, 0.3, 1e6
    r = solve_elasticity(
        discretize(bar(0.1)),
        ElasticProblem(
            young={"tout": E},
            poisson={"tout": nu},
            fixed={"x0": ["x"], "y0": ["y"], "z0": ["z"]},
            traction={"x1": [s, 0, 0]},
        ),
    )
    p = r.basis.mesh.p.T
    np.testing.assert_allclose(r.displacement[:, 0], s / E * p[:, 0], atol=1e-12)
    np.testing.assert_allclose(r.displacement[:, 1], -nu * s / E * p[:, 1], atol=1e-12)
    np.testing.assert_allclose(r.von_mises, s, rtol=1e-8)


def test_free_thermal_expansion_has_no_stress() -> None:
    """Delta T uniforme, dilatation libre : u = alpha Delta T x, sigma = 0 (couplage exact)."""
    mesh = bar(0.1)
    d = discretize(mesh)
    heat = solve_heat(
        d, HeatProblem(conductivity={"tout": 1.0}, temperature={"x0": 120.0, "x1": 120.0})
    )
    alpha = 23e-6
    r = solve_elasticity(
        d,
        ElasticProblem(
            young={"tout": 70e9},
            poisson={"tout": 0.33},
            fixed={"x0": ["x"], "y0": ["y"], "z0": ["z"]},
            expansion={"tout": alpha},
            temperature=heat,
            reference_temperature=20.0,
        ),
    )
    np.testing.assert_allclose(r.displacement, alpha * 100.0 * r.basis.mesh.p.T, atol=1e-12)
    assert np.abs(r.von_mises).max() < 1e-3  # Pa, contre des MPa dans la suite


def test_blocked_thermal_expansion_gives_the_hydrostatic_stress() -> None:
    mesh = bar(0.1)
    d = discretize(mesh)
    heat = solve_heat(d, HeatProblem(conductivity={"tout": 1.0}, temperature={"x0": 120.0}))
    E, nu, alpha = 70e9, 0.33, 23e-6
    faces: dict[str, list[Literal["x", "y", "z"]]] = {
        "x0": ["x"],
        "x1": ["x"],
        "y0": ["y"],
        "z0": ["z"],
    }
    r = solve_elasticity(
        d,
        ElasticProblem(
            young={"tout": E},
            poisson={"tout": nu},
            fixed=faces,
            plane="stress",
            expansion={"tout": alpha},
            temperature=heat,
            reference_temperature=20.0,
        ),
    )
    # Axe x bloqué, y et z libres : sigmaxx = -E alpha Delta T, autres composantes nulles.
    np.testing.assert_allclose(r.stress[:, 0, 0], -E * alpha * 100.0, rtol=1e-8)


def test_kirsch_plate_with_a_hole() -> None:
    """§8.3 : quart de plaque (W = 10 a) en traction, contraintes planes : Kt ≈ 3."""
    mesh = build_mesh(
        Geometry.model_validate(
            {
                "dim": 2,
                "shapes": [
                    {
                        "kind": "rectangle",
                        "id": "plaque",
                        "x": 0,
                        "y": 0,
                        "width": 10,
                        "height": 10,
                    },
                    {"kind": "disk", "id": "trou", "x": 0, "y": 0, "radius": 1},
                ],
                "operations": [
                    {"kind": "cut", "id": "quart", "target": ["plaque"], "tools": ["trou"]}
                ],
                "selections": [
                    {"kind": "domains", "name": "tout", "shapes": ["quart"]},
                    {"kind": "boundaries", "name": "sym_x", "box": [-1e-9, -1, -1, 1e-9, 11, 1]},
                    {"kind": "boundaries", "name": "sym_y", "box": [-1, -1e-9, -1, 11, 1e-9, 1]},
                    {
                        "kind": "boundaries",
                        "name": "charge",
                        "box": [10 - 1e-9, -1, -1, 10 + 1e-9, 11, 1],
                    },
                ],
                "mesh": {
                    "size_max": 1.0,
                    "refinements": [{"box": [0, 0, -1, 2, 2, 1], "size": 0.04}],
                },
            }
        )
    )
    r = solve_elasticity(
        discretize(mesh, 2),
        ElasticProblem(
            young={"tout": 1.0},
            poisson={"tout": 0.35},
            fixed={"sym_x": ["x"], "sym_y": ["y"]},
            traction={"charge": [1.0, 0.0]},
        ),
    )
    centres = mesh.points[mesh.cells[:, :3]].mean(axis=1)
    near = np.argsort(np.hypot(centres[:, 0], centres[:, 1] - 1.0))[:3]
    kt = r.stress[near, 0, 0].mean()
    assert 2.9 < kt < 3.15  # plaque finie : un peu au-dessus de 3


def test_ill_posed_problems_are_refused() -> None:
    d = discretize(square(0.25))
    with pytest.raises(FemError, match="constante"):
        solve_heat(d, HeatProblem(conductivity={"tout": 1.0}))
    with pytest.raises(FemError, match="inconnue"):
        solve_heat(d, HeatProblem(conductivity={"rien": 1.0}, temperature={"bord": 0.0}))
    with pytest.raises(FemError, match="aucun blocage"):
        solve_elasticity(d, ElasticProblem(young={"tout": 1.0}, poisson={"tout": 0.3}, fixed={}))
    with pytest.raises(FemError, match="Poisson"):
        solve_elasticity(
            d,
            ElasticProblem(young={"tout": 1.0}, poisson={"tout": 0.5}, fixed={"bord": ["x", "y"]}),
        )
