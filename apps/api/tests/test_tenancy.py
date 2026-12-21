"""Isolation entre organisations : API (IDOR/BOLA) et base de données (RLS)."""

from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any

import pytest
from fastapi.testclient import TestClient
from industria_api.main import app
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from support import DbSettings, Register

Message = MutableMapping[str, Any]


def test_project_of_another_organization_is_invisible(register: Register) -> None:
    alice, bob = register("alice@a.example", "A"), register("bob@b.example", "B")
    project = alice.post("/api/projects", json={"name": "Secret A", "sector": "pharma"}).json()
    url = f"/api/projects/{project['id']}"
    assert bob.get(url).status_code == 404
    assert bob.patch(url, json={"name": "piraté"}).status_code == 404
    assert bob.delete(url).status_code == 404
    assert bob.get("/api/projects").json() == []
    assert alice.get(url).json()["name"] == "Secret A"


def test_cannot_switch_to_an_organization_one_is_not_member_of(register: Register) -> None:
    alice, bob = register("alice@a.example", "A"), register("bob@b.example", "B")
    org_a = alice.get("/api/me").json()["active_organization_id"]
    r = bob.post("/api/me/active-organization", json={"organization_id": org_a})
    assert r.status_code == 404


def test_cannot_manage_members_of_another_organization(register: Register) -> None:
    alice, bob = register("alice@a.example", "A"), register("bob@b.example", "B")
    alice_id = alice.get("/api/me").json()["id"]
    assert bob.delete(f"/api/organization/members/{alice_id}").status_code == 404
    assert (
        bob.patch(f"/api/organization/members/{alice_id}", json={"role": "viewer"}).status_code
        == 404
    )


@pytest.fixture
def app_engine() -> Engine:
    return create_engine(DbSettings().test_database_url)  # type: ignore[call-arg]


def test_rls_blocks_cross_tenant_access_even_without_the_api(
    register: Register, app_engine: Engine
) -> None:
    alice, bob = register("alice@a.example", "A"), register("bob@b.example", "B")
    alice.post("/api/projects", json={"name": "Secret A", "sector": "pharma"})
    org_a = alice.get("/api/me").json()["active_organization_id"]
    org_b = bob.get("/api/me").json()["active_organization_id"]
    with app_engine.connect() as conn:
        conn.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": org_b})
        assert conn.scalar(text("SELECT count(*) FROM projects")) == 0
        assert conn.scalar(text("SELECT count(*) FROM organizations")) == 1
        with pytest.raises(DBAPIError, match="row-level security"):
            conn.execute(
                text(
                    "INSERT INTO projects (id, organization_id, name, sector, created_by) "
                    "SELECT gen_random_uuid(), :a, 'injecté', 'other', id FROM users LIMIT 1"
                ),
                {"a": org_a},
            )


def test_without_tenant_context_nothing_is_visible(register: Register, app_engine: Engine) -> None:
    alice = register("alice@a.example", "A")
    alice.post("/api/projects", json={"name": "P", "sector": "food"})
    with app_engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM projects")) == 0
        assert conn.scalar(text("SELECT count(*) FROM memberships")) == 0


def test_audit_log_is_append_only_for_the_application(
    register: Register, app_engine: Engine
) -> None:
    register("alice@a.example", "A")
    with app_engine.connect() as conn:
        for statement in ("UPDATE audit_events SET action = 'x'", "DELETE FROM audit_events"):
            with pytest.raises(DBAPIError, match="permission denied"):
                conn.execute(text(statement))
            conn.rollback()


def test_application_role_cannot_bypass_rls(app_engine: Engine) -> None:
    with app_engine.connect() as conn:
        bypass, superuser = conn.execute(
            text("SELECT rolbypassrls, rolsuper FROM pg_roles WHERE rolname = current_user")
        ).one()
    assert not bypass and not superuser


def test_writes_are_committed_before_the_response_is_sent(
    register: Register, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sinon un client rapide (création puis lecture) reçoit un 404 : échec e2e de 2026-12-21."""
    cookies = register("a@a.example").cookies
    events: list[str] = []
    commit = Session.commit

    def tracked_commit(self: Session) -> None:
        events.append("commit")
        commit(self)

    async def spy(
        scope: Message,
        receive: Callable[[], Awaitable[Message]],
        send: Callable[[Message], Awaitable[None]],
    ) -> None:
        async def spy_send(message: Message) -> None:
            if message["type"] == "http.response.start":
                events.append("response")
            await send(message)

        await app(scope, receive, spy_send)

    monkeypatch.setattr(Session, "commit", tracked_commit)
    client = TestClient(spy, headers={"X-Requested-With": "industria"}, cookies=cookies)
    assert client.post("/api/projects", json={"name": "P", "sector": "food"}).status_code == 201
    assert events.index("commit") < events.index("response")
