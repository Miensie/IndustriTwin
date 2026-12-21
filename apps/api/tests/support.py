"""Aides partagées par les tests de l'API (importables, contrairement à conftest)."""

import os
import re
from collections.abc import Callable

from fastapi.testclient import TestClient
from industria_api import mail
from industria_api.main import app
from pydantic_settings import BaseSettings, SettingsConfigDict


class DbSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    test_database_url: str
    test_database_admin_url: str


class FakeMailer:
    def __init__(self) -> None:
        self.sent: list[mail.Email] = []

    def send(self, email: mail.Email) -> None:
        self.sent.append(email)

    def token_for(self, to: str) -> str:
        """Jeton du dernier lien envoyé à cette adresse."""
        body = next(e.body for e in reversed(self.sent) if e.to.lower() == to.lower())
        match = re.search(r"token=([\w-]+)", body)
        assert match, body
        return match.group(1)


def new_client() -> TestClient:
    return TestClient(app, headers={"X-Requested-With": "industria"})


PASSWORD = "correct horse battery"


Register = Callable[..., TestClient]


def crash_without_result(*_args: object) -> None:
    """Cible du processus de calcul qui meurt sans rien envoyer (importable par « spawn »)."""
    os._exit(1)
