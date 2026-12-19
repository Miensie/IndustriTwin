"""M2 — Échangeur thermique contre-courant, stationnaire, méthode ε-NTU (docs/03 §4, M2).

Le profil axial T_h(x), T_c(x) est la solution exacte des bilans locaux en contre-courant ;
ses extrémités coïncident avec les températures de sortie données par ε-NTU.
"""

from collections.abc import Mapping

import numpy as np

from sim_core.contract import Model, SteadyResult, Variable

LIQUID = (273.15, 373.15)  # eau liquide à pression atmosphérique


def effectiveness(ntu: float, cr: float) -> float:
    """Efficacité d'un échangeur contre-courant, continue en C_r = 1.

    Forme réécrite avec expm1 : ε = A / (A + (1 - C_r) e^{-a}), A = 1 - e^{-a}, a = NTU (1 - C_r),
    qui tend vers NTU / (1 + NTU) sans perte de précision quand C_r → 1.
    """
    delta = 1.0 - cr
    if delta == 0.0:
        return ntu / (1.0 + ntu)
    a = ntu * delta
    gained = -np.expm1(-a)
    return float(gained / (gained + delta * np.exp(-a)))


def solve(p: Mapping[str, float], n_points: int) -> SteadyResult:
    c_h = p["m_dot_h"] * p["cp_h"]  # débits de capacité thermique [W/K]
    c_c = p["m_dot_c"] * p["cp_c"]
    c_min, c_max = min(c_h, c_c), max(c_h, c_c)
    ntu = p["UA"] / c_min
    cr = c_min / c_max
    eps = effectiveness(ntu, cr)
    q = eps * c_min * (p["T_h_in"] - p["T_c_in"])
    t_h_out = p["T_h_in"] - q / c_h
    t_c_out = p["T_c_in"] + q / c_c

    # Profil : le chaud entre en x = 0, le froid en x = L. Les bilans locaux
    # C_h dT_h/dx = -q', C_c dT_c/dx = -q', q' = (UA/L)(T_h - T_c), donnent
    # ΔT(x) = ΔT(0) e^{-kx}, k = (UA/L)(1/C_h - 1/C_c).
    length = p["L"]
    x = np.linspace(0.0, length, n_points)
    ua_l = p["UA"] / length
    k = ua_l * (1.0 / c_h - 1.0 / c_c)
    dt0 = p["T_h_in"] - t_c_out
    if abs(k * length) < 1.0:
        # ∫_0^x ΔT = ΔT(0) (1 - e^{-kx}) / k, avec expm1 : exact quand k → 0 (C_h = C_c).
        integral = dt0 * (x if k == 0.0 else -np.expm1(-k * x) / k)
    else:
        # ∫_0^x ΔT = (ΔT(0) - ΔT(x)) / k, l'exponentielle étant prise depuis l'extrémité où elle
        # décroît : elle ne déborde jamais, même quand l'échange est presque complet.
        dt_l = t_h_out - p["T_c_in"]
        dt_x = dt0 * np.exp(-k * x) if k > 0 else dt_l * np.exp(k * (length - x))
        integral = (dt0 - dt_x) / k
    return SteadyResult(
        position_m=x,
        profiles={
            "T_h": p["T_h_in"] - ua_l / c_h * integral,
            "T_c": t_c_out - ua_l / c_c * integral,
        },
        outputs={
            "Q": q,
            "epsilon": eps,
            "NTU": ntu,
            "C_r": cr,
            "T_h_out": t_h_out,
            "T_c_out": t_c_out,
        },
    )


def _temperature(name: str, symbol: str, description: str, default: float) -> Variable:
    return Variable(name, symbol, "K", description, default, (1.0, 5000.0), valid_range=LIQUID)


HEAT_EXCHANGER = Model(
    id="counterflow-exchanger",
    version="1.0.0",
    title="Échangeur thermique contre-courant (ε-NTU)",
    sector="transverse",
    level="equipment",
    summary="Puissance échangée et températures de sortie d'un échangeur à deux fluides en "
    "contre-courant, en régime stationnaire, avec le profil de température le long de l'échange.",
    equations=(
        r"C_h = \dot m_h c_{p,h},\quad C_c = \dot m_c c_{p,c},\quad "
        r"NTU = \frac{UA}{C_{min}},\quad C_r = \frac{C_{min}}{C_{max}}",
        r"\varepsilon = \frac{1-e^{-NTU(1-C_r)}}{1-C_r\,e^{-NTU(1-C_r)}}\;(C_r<1),\qquad "
        r"\varepsilon = \frac{NTU}{1+NTU}\;(C_r=1)",
        r"Q = \varepsilon\,C_{min}\,(T_{h,in}-T_{c,in})",
        r"C_h\frac{dT_h}{dx} = C_c\frac{dT_c}{dx} = -\frac{UA}{L}\,(T_h-T_c)",
    ),
    assumptions=(
        "Régime stationnaire.",
        "Écoulements à contre-courant : le fluide chaud entre en x = 0, le froid en x = L.",
        "Coefficient global d'échange U uniforme sur toute la surface.",
        "Capacités thermiques massiques constantes.",
        "Pas de pertes vers l'extérieur, pas de changement de phase.",
        "Conduction axiale négligée dans les fluides et la paroi.",
    ),
    limits=(
        "Ne représente pas les échangeurs co-courant, à courants croisés ou tubes-calandre.",
        "UA est une donnée d'entrée : il n'est pas calculé à partir de la géométrie ni des "
        "corrélations de convection.",
        "La longueur L ne sert qu'à tracer le profil ; elle n'influe pas sur Q.",
        "Si T_c,in dépasse T_h,in, les rôles s'inversent et Q devient négatif.",
    ),
    references=(
        "Méthode ε-NTU : Incropera, DeWitt, Bergman, Lavine, Fundamentals of Heat and Mass "
        "Transfer, chapitre 11 (échangeurs de chaleur).",
    ),
    parameters=(
        _temperature("T_h_in", "T_{h,in}", "Température d'entrée du fluide chaud", 363.15),
        Variable(
            "m_dot_h", r"\dot m_h", "kg/s", "Débit massique du fluide chaud", 0.5, (1e-9, 1e6)
        ),
        Variable(
            "cp_h", "c_{p,h}", "J/(kg*K)", "Capacité thermique du fluide chaud", 4186.0, (1.0, 1e5)
        ),
        _temperature("T_c_in", "T_{c,in}", "Température d'entrée du fluide froid", 288.15),
        Variable(
            "m_dot_c", r"\dot m_c", "kg/s", "Débit massique du fluide froid", 0.8, (1e-9, 1e6)
        ),
        Variable(
            "cp_c", "c_{p,c}", "J/(kg*K)", "Capacité thermique du fluide froid", 4186.0, (1.0, 1e5)
        ),
        Variable("UA", "UA", "W/K", "Conductance globale d'échange", 4000.0, (0.0, 1e9)),
        Variable("L", "L", "m", "Longueur d'échange (pour le profil)", 3.0, (1e-3, 1e4)),
    ),
    states=(
        _temperature("T_h", "T_h", "Température du fluide chaud", 293.15),
        _temperature("T_c", "T_c", "Température du fluide froid", 293.15),
    ),
    outputs=(
        Variable("Q", "Q", "W", "Puissance échangée", 0.0),
        Variable("epsilon", r"\varepsilon", "dimensionless", "Efficacité", 0.0),
        Variable("NTU", "NTU", "dimensionless", "Nombre d'unités de transfert", 0.0),
        Variable("C_r", "C_r", "dimensionless", "Rapport des débits de capacité", 0.0),
        Variable("T_h_out", "T_{h,out}", "K", "Température de sortie du fluide chaud", 0.0),
        Variable("T_c_out", "T_{c,out}", "K", "Température de sortie du fluide froid", 0.0),
    ),
    steady=solve,
)
