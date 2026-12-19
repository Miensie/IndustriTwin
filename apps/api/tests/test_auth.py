"""Authentification : inscription, vérification, connexion, sessions, réinitialisation."""

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from support import PASSWORD, FakeMailer, Register, new_client


def signup(client: TestClient, email: str, password: str = PASSWORD) -> int:
    r = client.post(
        "/api/auth/signup",
        json={"email": email, "password": password, "name": "Ada", "organization_name": "Acme"},
    )
    return r.status_code


def login(client: TestClient, email: str, password: str = PASSWORD) -> int:
    return client.post("/api/auth/login", json={"email": email, "password": password}).status_code


def test_full_signup_flow_and_cookie_flags(mailer: FakeMailer) -> None:
    client = new_client()
    assert signup(client, "ada@example.com") == 202
    assert login(client, "ada@example.com") == 403  # e-mail pas encore vérifié
    client.post("/api/auth/verify-email", json={"token": mailer.token_for("ada@example.com")})
    r = client.post("/api/auth/login", json={"email": "ada@example.com", "password": PASSWORD})
    assert r.status_code == 204
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    me = client.get("/api/me").json()
    assert me["email"] == "ada@example.com"
    assert [m["role"] for m in me["memberships"]] == ["owner"]
    assert me["active_organization_id"] == me["memberships"][0]["organization_id"]


def test_secrets_are_never_stored_in_clear(register: Register, admin_engine: Engine) -> None:
    client = register("ada@example.com")
    cookie = client.cookies["it_session"]
    with admin_engine.connect() as conn:
        pwd = conn.scalar(text("SELECT password_hash FROM users"))
        hashes = conn.scalars(text("SELECT token_hash FROM sessions")).all()
    assert pwd is not None and pwd.startswith("$argon2id$")
    assert cookie not in hashes and len(hashes) == 1


def test_wrong_password_and_unknown_account_look_identical(register: Register) -> None:
    register("ada@example.com")
    client = new_client()
    a = client.post("/api/auth/login", json={"email": "ada@example.com", "password": "x" * 12})
    b = client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "x" * 12})
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()


def test_signup_does_not_reveal_existing_accounts(
    register: Register, mailer: FakeMailer, admin_engine: Engine
) -> None:
    register("ada@example.com")
    client = new_client()
    r = client.post(
        "/api/auth/signup",
        json={
            "email": "ADA@example.com",
            "password": "y" * 12,
            "name": "Intrus",
            "organization_name": "X",
        },
    )
    assert r.status_code == 202
    assert mailer.sent[-1].subject == "Tentative d'inscription"
    with admin_engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM users")) == 1


def test_weak_password_is_rejected() -> None:
    assert signup(new_client(), "ada@example.com", password="court") == 422


def test_brute_force_is_throttled(register: Register) -> None:
    register("ada@example.com")
    client = new_client()
    for _ in range(5):
        assert login(client, "ada@example.com", "mauvais mot de passe") == 401
    assert login(client, "ada@example.com") == 429  # même avec le bon mot de passe


def test_password_reset_revokes_sessions_and_link_is_single_use(
    register: Register, mailer: FakeMailer
) -> None:
    old = register("ada@example.com")
    client = new_client()
    client.post("/api/auth/password-reset/request", json={"email": "ada@example.com"})
    token = mailer.token_for("ada@example.com")
    new_password = "nouveau mot de passe sûr"
    r = client.post(
        "/api/auth/password-reset/confirm", json={"token": token, "password": new_password}
    )
    assert r.status_code == 204
    assert old.get("/api/me").status_code == 401
    assert login(client, "ada@example.com", PASSWORD) == 401
    assert login(client, "ada@example.com", new_password) == 204
    again = client.post(
        "/api/auth/password-reset/confirm", json={"token": token, "password": "encore un autre"}
    )
    assert again.status_code == 400


def test_reset_request_for_unknown_email_sends_nothing(mailer: FakeMailer) -> None:
    r = new_client().post("/api/auth/password-reset/request", json={"email": "x@example.com"})
    assert r.status_code == 202 and mailer.sent == []


def test_logout_ends_session(register: Register) -> None:
    client = register("ada@example.com")
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/me").status_code == 401


def test_state_changing_request_without_csrf_header_is_refused(register: Register) -> None:
    client = register("ada@example.com")
    r = client.post(
        "/api/projects", json={"name": "P", "sector": "food"}, headers={"X-Requested-With": ""}
    )
    assert r.status_code == 403


def test_anonymous_requests_are_refused() -> None:
    client = new_client()
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/projects").status_code == 401


def test_outbox_mailer_writes_one_file_per_email(tmp_path: Path) -> None:
    import json

    from industria_api.mail import Email, OutboxMailer

    OutboxMailer(str(tmp_path / "outbox")).send(Email("a@x.example", "Sujet", "Lien : http://x"))
    (file,) = (tmp_path / "outbox").iterdir()
    assert json.loads(file.read_text(encoding="utf-8"))["to"] == "a@x.example"
