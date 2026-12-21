"""Point d'entrée FastAPI. Chaque module métier se branche par son routeur."""

from typing import Literal

import sim_core
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.middleware.base import RequestResponseEndpoint

from industria_api import auth, library, orgs, projects, studies

app = FastAPI(title="Matprocess API", version="0.1.0")
app.include_router(auth.router)
app.include_router(orgs.router)
app.include_router(projects.router)
app.include_router(library.router)
app.include_router(studies.router)

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
CSRF_HEADER, CSRF_VALUE = "x-requested-with", "industria"


@app.middleware("http")
async def csrf_guard(request: Request, call_next: RequestResponseEndpoint) -> Response:
    # Un en-tête personnalisé ne peut pas être envoyé par un autre site sans pré-requête CORS,
    # que l'API n'autorise pas. Complète le cookie SameSite=Lax (ADR 0001, décision 3).
    if request.method not in SAFE_METHODS and request.headers.get(CSRF_HEADER) != CSRF_VALUE:
        return JSONResponse({"detail": "Requête refusée (protection CSRF)."}, status_code=403)
    return await call_next(request)


class Health(BaseModel):
    status: Literal["ok"]
    sim_core_version: str


@app.get("/api/health")
def health() -> Health:
    return Health(status="ok", sim_core_version=sim_core.__version__)
