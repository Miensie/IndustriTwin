"""Base de test PostgreSQL réelle (TEST_DATABASE_URL), schéma recréé par les migrations."""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from industria_api import mail
from industria_api.config import get_settings
from industria_api.db import get_engine
from sqlalchemy import Engine, create_engine, text
from support import PASSWORD, DbSettings, FakeMailer, Register, new_client

API_DIR = Path(__file__).resolve().parents[1]
TABLES = (
    "audit_events, projects, invitations, memberships, organizations, auth_tokens, sessions, users"
)


@pytest.fixture(scope="session")
def admin_engine() -> Iterator[Engine]:
    s = DbSettings()  # type: ignore[call-arg]
    os.environ["DATABASE_URL"] = s.test_database_url
    os.environ["COOKIE_SECURE"] = "false"  # le client de test parle HTTP
    get_settings.cache_clear()
    get_engine.cache_clear()
    engine = create_engine(s.test_database_admin_url)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
        conn.execute(text("REVOKE ALL ON SCHEMA public FROM PUBLIC"))
    config = Config(str(API_DIR / "alembic.ini"))
    config.attributes["url"] = s.test_database_admin_url
    command.upgrade(config, "head")
    yield engine
    engine.dispose()


@pytest.fixture(autouse=True)
def clean_db(admin_engine: Engine) -> Iterator[None]:
    yield
    with admin_engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {TABLES} CASCADE"))


@pytest.fixture
def mailer(monkeypatch: pytest.MonkeyPatch) -> FakeMailer:
    fake = FakeMailer()
    monkeypatch.setattr(mail, "_mailer", fake)
    return fake


@pytest.fixture
def register(mailer: FakeMailer) -> Register:
    """Inscription, vérification de l'e-mail et connexion ; rend un client authentifié."""

    def _register(email: str, org: str = "Org") -> TestClient:
        client = new_client()
        r = client.post(
            "/api/auth/signup",
            json={
                "email": email,
                "password": PASSWORD,
                "name": email.split("@")[0],
                "organization_name": org,
            },
        )
        assert r.status_code == 202, r.text
        assert (
            client.post(
                "/api/auth/verify-email", json={"token": mailer.token_for(email)}
            ).status_code
            == 204
        )
        assert (
            client.post("/api/auth/login", json={"email": email, "password": PASSWORD}).status_code
            == 204
        )
        return client

    return _register
