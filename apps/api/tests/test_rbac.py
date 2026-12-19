"""Rôles et permissions (docs/04 §4), invitations, journal d'audit."""

from fastapi.testclient import TestClient
from support import FakeMailer, Register


def join(owner: TestClient, member: TestClient, email: str, role: str, mailer: FakeMailer) -> None:
    r = owner.post("/api/organization/invitations", json={"email": email, "role": role})
    assert r.status_code == 201, r.text
    r = member.post("/api/invitations/accept", json={"token": mailer.token_for(email)})
    assert r.status_code == 200, r.text
    assert r.json()["role"] == role


def test_invitation_gives_the_invited_role(register: Register, mailer: FakeMailer) -> None:
    owner, viewer = register("owner@a.example", "A"), register("viewer@x.example", "X")
    join(owner, viewer, "viewer@x.example", "viewer", mailer)
    assert viewer.get("/api/organization").json()["role"] == "viewer"
    roles = {m["email"]: m["role"] for m in owner.get("/api/organization/members").json()}
    assert roles == {"owner@a.example": "owner", "viewer@x.example": "viewer"}


def test_invitation_cannot_be_used_by_another_account(
    register: Register, mailer: FakeMailer
) -> None:
    owner, intruder = register("owner@a.example", "A"), register("intruder@x.example", "X")
    owner.post("/api/organization/invitations", json={"email": "bob@x.example", "role": "admin"})
    r = intruder.post("/api/invitations/accept", json={"token": mailer.token_for("bob@x.example")})
    assert r.status_code == 403


def test_owner_role_cannot_be_invited(register: Register) -> None:
    owner = register("owner@a.example", "A")
    r = owner.post("/api/organization/invitations", json={"email": "x@x.example", "role": "owner"})
    assert r.status_code == 422


def test_viewer_reads_but_cannot_write(register: Register, mailer: FakeMailer) -> None:
    owner, viewer = register("owner@a.example", "A"), register("viewer@x.example", "X")
    owner.post("/api/projects", json={"name": "P", "sector": "food"})
    join(owner, viewer, "viewer@x.example", "viewer", mailer)
    assert len(viewer.get("/api/projects").json()) == 1
    assert viewer.post("/api/projects", json={"name": "Q", "sector": "food"}).status_code == 403
    assert (
        viewer.post(
            "/api/organization/invitations", json={"email": "z@x.example", "role": "viewer"}
        ).status_code
        == 403
    )
    assert viewer.get("/api/organization/audit-events").status_code == 403


def test_engineer_edits_projects_but_not_members(register: Register, mailer: FakeMailer) -> None:
    owner, eng = register("owner@a.example", "A"), register("eng@x.example", "X")
    join(owner, eng, "eng@x.example", "engineer", mailer)
    assert eng.post("/api/projects", json={"name": "Q", "sector": "brewing"}).status_code == 201
    owner_id = owner.get("/api/me").json()["id"]
    assert (
        eng.patch(f"/api/organization/members/{owner_id}", json={"role": "viewer"}).status_code
        == 403
    )


def test_admin_cannot_touch_owner_roles(register: Register, mailer: FakeMailer) -> None:
    owner, admin = register("owner@a.example", "A"), register("admin@x.example", "X")
    join(owner, admin, "admin@x.example", "admin", mailer)
    owner_id = owner.get("/api/me").json()["id"]
    admin_id = admin.get("/api/me").json()["id"]
    assert (
        admin.patch(f"/api/organization/members/{owner_id}", json={"role": "viewer"}).status_code
        == 403
    )
    assert (
        admin.patch(f"/api/organization/members/{admin_id}", json={"role": "owner"}).status_code
        == 403
    )
    assert admin.delete(f"/api/organization/members/{owner_id}").status_code == 403


def test_last_owner_cannot_leave_or_be_demoted(register: Register) -> None:
    owner = register("owner@a.example", "A")
    owner_id = owner.get("/api/me").json()["id"]
    assert (
        owner.patch(f"/api/organization/members/{owner_id}", json={"role": "admin"}).status_code
        == 409
    )
    assert owner.delete(f"/api/organization/members/{owner_id}").status_code == 409


def test_removed_member_loses_access_immediately(register: Register, mailer: FakeMailer) -> None:
    owner, eng = register("owner@a.example", "A"), register("eng@x.example", "X")
    join(owner, eng, "eng@x.example", "engineer", mailer)
    project = owner.post("/api/projects", json={"name": "P", "sector": "food"}).json()
    eng_id = eng.get("/api/me").json()["id"]
    assert owner.delete(f"/api/organization/members/{eng_id}").status_code == 204
    assert eng.get(f"/api/projects/{project['id']}").status_code == 409  # plus d'org active


def test_audit_log_records_sensitive_actions(register: Register, mailer: FakeMailer) -> None:
    owner, eng = register("owner@a.example", "A"), register("eng@x.example", "X")
    join(owner, eng, "eng@x.example", "engineer", mailer)
    owner.post("/api/projects", json={"name": "P", "sector": "food"})
    actions = [e["action"] for e in owner.get("/api/organization/audit-events").json()]
    for expected in ("auth.signup", "member.invited", "member.joined", "project.created"):
        assert expected in actions
