"""Bibliothèque de modèles. Un modèle n'y figure que si ses tests de validation passent."""

from sim_core.contract import Model
from sim_core.models.cstr import CSTR
from sim_core.models.heat_exchanger import HEAT_EXCHANGER
from sim_core.models.heated_tank import HEATED_TANK

LIBRARY: dict[str, Model] = {m.id: m for m in (HEATED_TANK, HEAT_EXCHANGER, CSTR)}

__all__ = ["CSTR", "HEATED_TANK", "HEAT_EXCHANGER", "LIBRARY"]
