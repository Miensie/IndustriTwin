"""M3 — Réacteur parfaitement agité continu, A → B d'ordre 1, isotherme (docs/03 §4, M3)."""

from collections.abc import Mapping

import numpy as np
from scipy.constants import R

from sim_core.contract import FloatArray, Model, Variable


def rate_constant(p: Mapping[str, float]) -> float:
    return p["k0"] * float(np.exp(-p["Ea"] / (R * p["T"])))


def rhs(t: float, y: FloatArray, p: Mapping[str, float]) -> FloatArray:
    c_a, c_b = y
    dilution = p["F"] / p["V"]
    reaction = rate_constant(p) * c_a
    return np.array([dilution * (p["C_A0"] - c_a) - reaction, -dilution * c_b + reaction])


CSTR = Model(
    id="cstr-first-order",
    version="1.0.0",
    title="Réacteur parfaitement agité continu (A → B, ordre 1, isotherme)",
    sector="chimie",
    level="equipment",
    summary="Concentrations dans un réacteur continu parfaitement agité, à température constante.",
    equations=(
        r"\frac{dC_A}{dt} = \frac{F}{V}(C_{A0}-C_A) - k(T)\,C_A",
        r"\frac{dC_B}{dt} = -\frac{F}{V}C_B + k(T)\,C_A",
        r"k(T) = k_0\,e^{-E_a/(RT)}",
    ),
    assumptions=(
        "Mélange parfait : concentrations uniformes dans le réacteur.",
        "Volume réactionnel et masse volumique constants.",
        "Réaction irréversible A → B, du premier ordre en A.",
        "Température constante (isotherme) : aucun bilan thermique.",
        "L'alimentation ne contient pas de B.",
    ),
    limits=(
        "Le cas non isotherme peut admettre plusieurs états stationnaires ; il n'est pas "
        "couvert par ce modèle.",
        "Constante cinétique d'Arrhenius supposée valable sur toute la plage de température.",
        "Valeurs par défaut illustratives, à remplacer par des données cinétiques mesurées.",
    ),
    references=(
        "Fogler, Elements of Chemical Reaction Engineering, chap. 5 (CSTR, cinétique d'ordre 1).",
    ),
    parameters=(
        Variable("F", "F", "m**3/s", "Débit volumique d'alimentation", 1e-3, (0.0, 1e3)),
        Variable("V", "V", "m**3", "Volume réactionnel", 1.0, (1e-9, 1e5)),
        Variable(
            "C_A0",
            "C_{A0}",
            "mol/m**3",
            "Concentration de A dans l'alimentation",
            1000.0,
            (0.0, 1e6),
        ),
        Variable("k0", "k_0", "1/s", "Facteur pré-exponentiel", 1e7, (0.0, 1e20)),
        Variable(
            "Ea", "E_a", "J/mol", "Énergie d'activation", 60e3, (0.0, 1e6), valid_range=(0.0, 300e3)
        ),
        Variable(
            "T",
            "T",
            "K",
            "Température du réacteur",
            330.0,
            (1.0, 5000.0),
            valid_range=(250.0, 600.0),
        ),
    ),
    states=(
        Variable("C_A", "C_A", "mol/m**3", "Concentration de A", 0.0, (0.0, 1e6)),
        Variable("C_B", "C_B", "mol/m**3", "Concentration de B", 0.0, (0.0, 1e6)),
    ),
    rhs=rhs,
    default_horizon_s=3600.0,
    default_method="LSODA",
)
