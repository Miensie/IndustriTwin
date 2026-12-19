"""Point d'entrée FastAPI. Les modules métier s'y brancheront chacun par un routeur."""

from typing import Literal

import sim_core
from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="INDUSTRIA TWIN API", version="0.1.0")


class Health(BaseModel):
    status: Literal["ok"]
    sim_core_version: str


@app.get("/api/health")
def health() -> Health:
    return Health(status="ok", sim_core_version=sim_core.__version__)
