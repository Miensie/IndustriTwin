"""M1 — Réservoir agité chauffé / refroidi (docs/03 §4, M1)."""

from collections.abc import Mapping

import numpy as np

from sim_core.contract import FloatArray, Model, Variable


def rhs(t: float, y: FloatArray, p: Mapping[str, float]) -> FloatArray:
    (temp,) = y
    heat = (
        p["m_dot_in"] * p["cp"] * (p["T_in"] - temp)
        + p["Q_heat"]
        - p["UA"] * (temp - p["T_amb"])
        - p["Q_cool"]
    )
    return np.array([heat / (p["m"] * p["cp"])])


HEATED_TANK = Model(
    id="heated-tank",
    version="1.0.0",
    title="Réservoir agité chauffé / refroidi",
    sector="transverse",
    level="equipment",
    summary="Température d'un liquide parfaitement mélangé, alimenté, chauffé, refroidi et "
    "échangeant avec l'ambiance.",
    equations=(
        r"m\,c_p\,\frac{dT}{dt} = \dot m_{in} c_p (T_{in}-T) + Q_{chauffe} - UA\,(T-T_{amb})"
        r" - Q_{froid}",
    ),
    assumptions=(
        "Mélange parfait : température uniforme dans la cuve.",
        "Masse de liquide constante (débit sortant égal au débit entrant).",
        "Capacité thermique massique constante.",
        "Pas de changement de phase.",
        "Puissances de chauffe et de refroidissement constantes et imposées (pas de régulation).",
    ),
    limits=(
        "Ne représente ni gradient thermique ni stratification.",
        "Domaine validé : eau liquide entre 0 et 100 °C à pression atmosphérique ; un "
        "avertissement est émis si la température en sort.",
        "Valeurs par défaut illustratives, à remplacer par celles de l'installation.",
    ),
    references=(
        "Bilan d'énergie d'un système ouvert parfaitement agité ; voir par exemple "
        "Seborg et al., Process Dynamics and Control, chap. 2.",
    ),
    parameters=(
        Variable("m", "m", "kg", "Masse de liquide dans la cuve", 1000.0, (1e-6, 1e9)),
        Variable("cp", "c_p", "J/(kg*K)", "Capacité thermique massique", 4186.0, (1.0, 1e5)),
        Variable("m_dot_in", r"\dot m_{in}", "kg/s", "Débit massique entrant", 0.5, (0.0, 1e6)),
        Variable("T_in", "T_{in}", "K", "Température d'alimentation", 288.15, (1.0, 5000.0)),
        Variable("Q_heat", "Q_{chauffe}", "W", "Puissance de chauffe", 50e3, (0.0, 1e9)),
        Variable("UA", "UA", "W/K", "Conductance des pertes vers l'ambiance", 500.0, (0.0, 1e8)),
        Variable("T_amb", "T_{amb}", "K", "Température ambiante", 293.15, (1.0, 5000.0)),
        Variable("Q_cool", "Q_{froid}", "W", "Puissance de refroidissement", 0.0, (0.0, 1e9)),
    ),
    states=(
        Variable(
            "T",
            "T",
            "K",
            "Température du liquide",
            293.15,
            (1.0, 5000.0),
            valid_range=(273.15, 373.15),
        ),
    ),
    rhs=rhs,
    default_horizon_s=4 * 3600.0,
    default_method="RK45",
)
