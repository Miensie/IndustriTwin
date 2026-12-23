"""Démonstrateurs D5 (moule, §12.3) et D6 (patte, §12.4) construits depuis une FemStudy."""

import copy
from typing import Any

import pytest
from engine_fem.study import FemStudy, simulate_fem
from pydantic import ValidationError
from test_geometry import MOULE, PATTE


def q(value: float, unit: str) -> dict[str, Any]:
    return {"value": value, "unit": unit, "source": "illustrative"}


def d5(t_water: float) -> FemStudy:
    geometry = copy.deepcopy(MOULE)
    geometry["selections"] += [
        {"kind": "boundaries", "name": "exterieur", "exclude": ["canaux_bas", "canaux_haut"]},
    ]
    water = {"kind": "convection", "value": q(t_water, "degC"), "h": q(3000, "W/(m**2*K)")}
    return FemStudy.model_validate(
        {
            "geometry": geometry,
            "materials": [
                {
                    "domains": "acier",
                    "conductivity": q(30, "W/(m*K)"),
                    "density": q(7800, "kg/m**3"),
                    "heat_capacity": q(480, "J/(kg*K)"),
                },
                {
                    "domains": "polymere",
                    "conductivity": q(0.25, "W/(m*K)"),
                    "density": q(950, "kg/m**3"),
                    "heat_capacity": q(2500, "J/(kg*K)"),
                },
            ],
            "heat": {
                "boundaries": [
                    {"boundary": "canaux_bas", **water},
                    {"boundary": "canaux_haut", **water},
                    {
                        "boundary": "exterieur",
                        "kind": "convection",
                        "value": q(25, "degC"),
                        "h": q(10, "W/(m**2*K)"),
                    },
                ],
                # Comme le cours : les nœuds de l'interface partent à la température de l'acier
                # (la sélection citée en dernier l'emporte). L'inverse ajoute 1,5 à 2,5 s.
                "initial": [
                    {"domains": "polymere", "value": q(230, "degC")},
                    {"domains": "acier", "value": q(50, "degC")},
                ],
                "horizon": q(60, "s"),
                "step": q(0.25, "s"),
            },
            "probes": [{"name": "centre", "point": [0.050, 0.030]}],
            "threshold": {"probe": "centre", "value": q(80, "degC")},
        }
    )


def test_d5_mould_cooling_time_follows_the_course() -> None:
    """Cours §12.3.4 : 31,5 s avec de l'eau à 20 °C, 37,5 s à 60 °C (pas de 0,25 s)."""
    times = {t: simulate_fem(d5(t)).outputs["t_threshold"] for t in (20.0, 60.0)}
    assert times[20.0] == pytest.approx(31.5, abs=0.25)  # un pas de temps
    assert times[60.0] == pytest.approx(37.5, abs=0.25)


def d6(size_max: float) -> FemStudy:
    geometry = copy.deepcopy(PATTE) | {"mesh": {"size_max": size_max, "size_min": 0.0010}}
    geometry["selections"] = [
        {"kind": "domains", "name": "alu", "shapes": ["patte"]},
        *geometry["selections"],
        {"kind": "boundaries", "name": "air", "exclude": ["encastrement", "trou"]},
    ]
    return FemStudy.model_validate(
        {
            "geometry": geometry,
            "materials": [
                {
                    "domains": "alu",
                    "conductivity": q(160, "W/(m*K)"),
                    "young": q(70, "GPa"),
                    "poisson": q(0.33, "dimensionless"),
                    "expansion": q(23e-6, "1/K"),
                }
            ],
            "heat": {
                "boundaries": [
                    {"boundary": "encastrement", "kind": "temperature", "value": q(20, "degC")},
                    {"boundary": "trou", "kind": "temperature", "value": q(120, "degC")},
                    {
                        "boundary": "air",
                        "kind": "convection",
                        "value": q(20, "degC"),
                        "h": q(15, "W/(m**2*K)"),
                    },
                ]
            },
            "mechanics": {
                "supports": [{"boundary": "encastrement", "components": ["x", "y", "z"]}],
                "reference_temperature": q(20, "degC"),
            },
        }
    )


def test_d6_bracket_thermal_stress() -> None:
    """Cours §12.4 : températures bornées par les conditions imposées ; le déplacement maximal
    converge en raffinant (la contrainte maximale, au bord encastré, est singulière)."""
    coarse, fine = simulate_fem(d6(0.004)), simulate_fem(d6(0.0022))
    assert fine.outputs["T_min"] == pytest.approx(293.15, abs=1e-6)
    assert fine.outputs["T_max"] == pytest.approx(393.15, abs=1e-6)
    u_coarse, u_fine = coarse.outputs["displacement_max"], fine.outputs["displacement_max"]
    assert u_fine == pytest.approx(u_coarse, rel=0.03)
    # Ordre de grandeur : 23e-6 /K x 100 K x 70 mm (encastrement-trou) = 160 µm au plus.
    assert 20e-6 < u_fine < 200e-6
    assert 10e6 < fine.outputs["von_mises_max"] < 500e6


def test_inconsistent_studies_are_refused() -> None:
    base = d6(0.004).model_dump(mode="json")
    with pytest.raises(ValidationError, match="température de référence"):
        FemStudy.model_validate(
            base | {"mechanics": {**base["mechanics"], "reference_temperature": None}}
        )
    with pytest.raises(ValidationError, match="inconnue"):
        FemStudy.model_validate(base | {"materials": [{**base["materials"][0], "domains": "x"}]})
    with pytest.raises(ValidationError, match="au moins une physique"):
        FemStudy.model_validate(base | {"heat": None, "mechanics": None})
    with pytest.raises(ValidationError, match="h est requis"):
        FemStudy.model_validate(
            base
            | {
                "heat": {
                    "boundaries": [
                        {"boundary": "air", "kind": "convection", "value": q(20, "degC")}
                    ]
                }
            }
        )
