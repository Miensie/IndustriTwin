"""Bibliothèque de modèles : fiches lues directement dans sim-core (source unique)."""

import math
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sim_core.contract import Model, Variable
from sim_core.models import LIBRARY

from industria_api.deps import current_auth
from industria_api.i18n import tr

router = APIRouter(prefix="/api/library", tags=["library"], dependencies=[Depends(current_auth)])


class VariableOut(BaseModel):
    name: str
    symbol: str
    unit: str
    description: str
    default: float
    bounds: tuple[float | None, float | None]  # None = non borné
    valid_range: tuple[float, float] | None
    illustrative_default: bool


class ModelCard(BaseModel):
    id: str
    version: str
    title: str
    sector: str
    level: str
    summary: str
    equations: list[str]
    assumptions: list[str]
    limits: list[str]
    references: list[str]
    parameters: list[VariableOut]
    states: list[VariableOut]
    default_horizon_s: float
    default_method: str
    axis: Literal["time", "position"]  # position : modèle stationnaire, profils le long de x
    outputs: list[VariableOut]  # grandeurs scalaires calculées (modèle stationnaire)


_SUPERSCRIPTS = (("dimensionless", ""), ("**-1", "⁻¹"), ("**2", "²"), ("**3", "³"), ("*", "·"))


def pretty_unit(unit: str) -> str:
    """Notation d'ingénieur pour l'affichage (m**3/s → m³/s) ; les données gardent la forme pint."""
    for raw, shown in _SUPERSCRIPTS:
        unit = unit.replace(raw, shown)
    return unit


def _finite(x: float) -> float | None:
    return x if math.isfinite(x) else None


def _variable(v: Variable) -> VariableOut:
    return VariableOut(
        name=v.name,
        symbol=v.symbol,
        unit=pretty_unit(v.unit),
        description=tr(v.description),
        default=v.default,
        bounds=(_finite(v.bounds[0]), _finite(v.bounds[1])),
        valid_range=v.valid_range,
        illustrative_default=v.illustrative_default,
    )


def card(model: Model) -> ModelCard:
    return ModelCard(
        id=model.id,
        version=model.version,
        title=tr(model.title),
        sector=model.sector,
        level=model.level,
        summary=tr(model.summary),
        equations=list(model.equations),
        assumptions=[tr(a) for a in model.assumptions],
        limits=[tr(x) for x in model.limits],
        references=[tr(x) for x in model.references],
        parameters=[_variable(v) for v in model.parameters],
        states=[_variable(v) for v in model.states],
        default_horizon_s=model.default_horizon_s,
        default_method=model.default_method,
        axis=model.axis,
        outputs=[_variable(v) for v in model.outputs],
    )


def get_model(model_id: str, version: str | None = None) -> Model:
    """Modèle de la bibliothèque, à la version demandée si elle est précisée."""
    model = LIBRARY.get(model_id)
    if model is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Modèle introuvable dans la bibliothèque.")
    if version is not None and model.version != version:
        # shortcut: une seule version par modèle dans sim-core ; conserver les anciennes versions
        # dans la bibliothèque dès qu'un modèle évolue, pour que les études restent exécutables.
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"La version {version} du modèle n'est plus disponible."
        )
    return model


@router.get("/models")
def list_models() -> list[ModelCard]:
    return [card(m) for m in LIBRARY.values()]


@router.get("/models/{model_id}")
def get_model_card(model_id: str) -> ModelCard:
    return card(get_model(model_id))
