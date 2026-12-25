"""Point d'entrée FastAPI. Chaque module métier se branche par son routeur."""

from typing import Literal

import sim_core
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.middleware.base import RequestResponseEndpoint

from industria_api import auth, copilot, library, orgs, projects, studies
from industria_api.i18n import LOCALE, locale_from, tr, tr_any

app = FastAPI(title="Matprocess API", version="0.1.0")
app.include_router(auth.router)
app.include_router(orgs.router)
app.include_router(projects.router)
app.include_router(library.router)
app.include_router(studies.router)
app.include_router(copilot.router)

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
CSRF_HEADER, CSRF_VALUE = "x-requested-with", "industria"


@app.exception_handler(HTTPException)
async def translated_http_exception(request: Request, exc: HTTPException) -> Response:
    """Messages d'erreur dans la langue de la requête (le code les écrit en français)."""
    # Copie : certaines exceptions sont partagées entre requêtes et gardent leur français.
    translated = HTTPException(exc.status_code, tr_any(exc.detail), exc.headers)
    return await http_exception_handler(request, translated)


@app.middleware("http")
async def csrf_guard(request: Request, call_next: RequestResponseEndpoint) -> Response:
    # Un en-tête personnalisé ne peut pas être envoyé par un autre site sans pré-requête CORS,
    # que l'API n'autorise pas. Complète le cookie SameSite=Lax (ADR 0001, décision 3).
    if request.method not in SAFE_METHODS and request.headers.get(CSRF_HEADER) != CSRF_VALUE:
        return JSONResponse({"detail": tr("Requête refusée (protection CSRF).")}, status_code=403)
    return await call_next(request)


# Déclaré après csrf_guard, donc exécuté avant lui : la langue est connue de tout le traitement.
@app.middleware("http")
async def request_locale(request: Request, call_next: RequestResponseEndpoint) -> Response:
    # Langue choisie sur le site (cookie « lang », envoyé aussi par les liens PDF), sinon navigateur
    LOCALE.set(locale_from(request.cookies.get("lang") or request.headers.get("accept-language")))
    return await call_next(request)


class Health(BaseModel):
    status: Literal["ok"]
    sim_core_version: str


@app.get("/api/health")
def health() -> Health:
    return Health(status="ok", sim_core_version=sim_core.__version__)
