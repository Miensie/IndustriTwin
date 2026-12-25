"""Organisations, membres, invitations et journal d'audit (docs/04 §4)."""

import uuid
from datetime import datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, EmailStr, Field, StringConstraints
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError

from industria_api import audit
from industria_api.config import get_settings
from industria_api.db import set_tenant
from industria_api.deps import CurrentAuth, OrgContext, client_ip, now, require
from industria_api.i18n import tr
from industria_api.mail import Email, get_mailer
from industria_api.security import Permission, Role, new_token, token_hash
from industria_api.tables import (
    AuditEvent,
    Invitation,
    Membership,
    Organization,
    User,
    UserSession,
    new_id,
)

router = APIRouter(prefix="/api", tags=["organizations"])

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
InvitableRole = Literal["admin", "engineer", "analyst", "viewer"]

Viewer = Annotated[OrgContext, Depends(require(Permission.VIEW))]
OrgManager = Annotated[OrgContext, Depends(require(Permission.MANAGE_ORGANIZATION))]
MemberManager = Annotated[OrgContext, Depends(require(Permission.MANAGE_MEMBERS))]
Auditor = Annotated[OrgContext, Depends(require(Permission.VIEW_AUDIT))]

MEMBER_NOT_FOUND = HTTPException(status.HTTP_404_NOT_FOUND, "Membre introuvable.")


class OrganizationIn(BaseModel):
    name: Name


class OrganizationOut(BaseModel):
    id: uuid.UUID
    name: str
    role: Role


class MemberOut(BaseModel):
    user_id: uuid.UUID
    name: str
    email: str
    role: Role
    joined_at: datetime


class InvitationIn(BaseModel):
    email: EmailStr
    role: InvitableRole


class InvitationOut(BaseModel):
    id: uuid.UUID
    email: str
    role: Role
    expires_at: datetime


class AcceptIn(BaseModel):
    token: Annotated[str, Field(min_length=20, max_length=100)]


class RoleIn(BaseModel):
    role: Role


class AuditEventOut(BaseModel):
    id: uuid.UUID
    action: str
    actor_user_id: uuid.UUID | None
    target_type: str | None
    target_id: str | None
    occurred_at: datetime
    metadata: dict[str, Any]


@router.post("/organizations", status_code=status.HTTP_201_CREATED)
def create_organization(body: OrganizationIn, auth: CurrentAuth) -> OrganizationOut:
    org = Organization(id=new_id(), name=body.name)
    set_tenant(auth.db, user_id=auth.user.id, org_id=org.id)
    auth.db.add(org)
    auth.db.flush()
    auth.db.add(Membership(organization_id=org.id, user_id=auth.user.id, role=Role.OWNER))
    auth.session.active_org_id = org.id
    audit.record(auth.db, "organization.created", org_id=org.id, actor=auth.user.id)
    return OrganizationOut(id=org.id, name=org.name, role=Role.OWNER)


@router.get("/organization")
def get_organization(ctx: Viewer) -> OrganizationOut:
    org = ctx.db.get_one(Organization, ctx.org_id)
    return OrganizationOut(id=org.id, name=org.name, role=ctx.role)


@router.patch("/organization")
def rename_organization(body: OrganizationIn, ctx: OrgManager) -> OrganizationOut:
    org = ctx.db.get_one(Organization, ctx.org_id)
    audit.record(
        ctx.db,
        "organization.renamed",
        org_id=ctx.org_id,
        actor=ctx.user.id,
        previous=org.name,
        new=body.name,
    )
    org.name = body.name
    return OrganizationOut(id=org.id, name=org.name, role=ctx.role)


@router.get("/organization/members")
def list_members(ctx: Viewer) -> list[MemberOut]:
    rows = ctx.db.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.organization_id == ctx.org_id)
        .order_by(Membership.created_at)
    ).all()
    return [
        MemberOut(
            user_id=u.id, name=u.name, email=u.email, role=Role(m.role), joined_at=m.created_at
        )
        for m, u in rows
    ]


@router.post("/organization/invitations", status_code=status.HTTP_201_CREATED)
def invite(body: InvitationIn, ctx: MemberManager) -> InvitationOut:
    settings = get_settings()
    if ctx.user.email_verified_at is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Vérifiez d'abord votre adresse e-mail.")
    already = ctx.db.scalar(
        select(Membership.user_id)
        .join(User, User.id == Membership.user_id)
        .where(Membership.organization_id == ctx.org_id, User.email == body.email)
    )
    if already is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette personne est déjà membre.")
    token, digest = new_token()
    invitation = Invitation(
        organization_id=ctx.org_id,
        email=body.email,
        role=body.role,
        token_hash=digest,
        invited_by=ctx.user.id,
        expires_at=now() + timedelta(days=settings.invitation_days),
    )
    ctx.db.add(invitation)
    ctx.db.flush()
    org = ctx.db.get_one(Organization, ctx.org_id)
    link = f"{settings.app_base_url}/invitation?token={token}"
    get_mailer().send(
        Email(
            body.email,
            tr(f"Invitation à rejoindre {org.name}"),
            tr(f"{ctx.user.name} vous invite à rejoindre {org.name} sur Matprocess : {link}"),
        )
    )
    audit.record(
        ctx.db,
        "member.invited",
        org_id=ctx.org_id,
        actor=ctx.user.id,
        target_type="invitation",
        target_id=invitation.id,
        role=body.role,
    )
    return InvitationOut(
        id=invitation.id,
        email=invitation.email,
        role=Role(invitation.role),
        expires_at=invitation.expires_at,
    )


@router.post("/invitations/accept")
def accept_invitation(body: AcceptIn, auth: CurrentAuth, request: Request) -> OrganizationOut:
    digest = token_hash(body.token)
    org_id = auth.db.scalar(text("SELECT invitation_org(:h)"), {"h": digest})
    if org_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation invalide ou expirée.")
    set_tenant(auth.db, user_id=auth.user.id, org_id=org_id)
    invitation = auth.db.scalars(
        select(Invitation).where(Invitation.token_hash == digest).with_for_update()
    ).one()
    if invitation.email.lower() != auth.user.email.lower():
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Cette invitation est destinée à une autre adresse e-mail."
        )
    invitation.accepted_at = now()
    try:
        with auth.db.begin_nested():
            auth.db.add(
                Membership(
                    organization_id=org_id,
                    user_id=auth.user.id,
                    role=invitation.role,
                    invited_by=invitation.invited_by,
                )
            )
    except IntegrityError:
        pass  # déjà membre : l'invitation est simplement consommée
    auth.session.active_org_id = org_id
    audit.record(
        auth.db,
        "member.joined",
        org_id=org_id,
        actor=auth.user.id,
        target_type="user",
        target_id=auth.user.id,
        ip=client_ip(request),
    )
    org = auth.db.get_one(Organization, org_id)
    role = auth.db.scalar(
        select(Membership.role).where(
            Membership.organization_id == org_id, Membership.user_id == auth.user.id
        )
    )
    return OrganizationOut(id=org.id, name=org.name, role=Role(role or invitation.role))


def _membership(ctx: OrgContext, user_id: uuid.UUID) -> Membership:
    member = ctx.db.get(Membership, (ctx.org_id, user_id), with_for_update=True)
    if member is None:
        raise MEMBER_NOT_FOUND
    return member


def _owner_count(ctx: OrgContext) -> int:
    return (
        ctx.db.scalar(
            select(func.count())
            .select_from(Membership)
            .where(Membership.organization_id == ctx.org_id, Membership.role == Role.OWNER)
        )
        or 0
    )


def _check_can_manage(ctx: OrgContext, member: Membership, new_role: Role | None) -> None:
    touches_owner = member.role == Role.OWNER or new_role == Role.OWNER
    if touches_owner and ctx.role != Role.OWNER:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Seul un propriétaire peut modifier un rôle de propriétaire."
        )
    if member.role == Role.OWNER and new_role != Role.OWNER and _owner_count(ctx) == 1:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "L'organisation doit garder au moins un propriétaire."
        )


@router.patch("/organization/members/{user_id}")
def change_role(user_id: uuid.UUID, body: RoleIn, ctx: MemberManager) -> MemberOut:
    member = _membership(ctx, user_id)
    _check_can_manage(ctx, member, body.role)
    audit.record(
        ctx.db,
        "member.role_changed",
        org_id=ctx.org_id,
        actor=ctx.user.id,
        target_type="user",
        target_id=user_id,
        previous=member.role,
        new=body.role,
    )
    member.role = body.role
    user = ctx.db.get_one(User, user_id)
    return MemberOut(
        user_id=user.id,
        name=user.name,
        email=user.email,
        role=body.role,
        joined_at=member.created_at,
    )


@router.delete("/organization/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(user_id: uuid.UUID, ctx: Viewer) -> None:
    # Chacun peut quitter l'organisation ; retirer un autre membre exige MANAGE_MEMBERS.
    if user_id != ctx.user.id and not ctx.can(Permission.MANAGE_MEMBERS):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Votre rôle ne permet pas cette action.")
    member = _membership(ctx, user_id)
    _check_can_manage(ctx, member, None)
    ctx.db.delete(member)
    ctx.db.execute(
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.active_org_id == ctx.org_id)
        .values(active_org_id=None)
    )
    audit.record(
        ctx.db,
        "member.removed",
        org_id=ctx.org_id,
        actor=ctx.user.id,
        target_type="user",
        target_id=user_id,
    )


@router.get("/organization/audit-events")
def list_audit_events(
    ctx: Auditor,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    before: datetime | None = None,
) -> list[AuditEventOut]:
    query = select(AuditEvent).where(AuditEvent.organization_id == ctx.org_id)
    if before is not None:
        query = query.where(AuditEvent.occurred_at < before)
    events = ctx.db.scalars(query.order_by(AuditEvent.occurred_at.desc()).limit(limit))
    return [
        AuditEventOut(
            id=e.id,
            action=e.action,
            actor_user_id=e.actor_user_id,
            target_type=e.target_type,
            target_id=e.target_id,
            occurred_at=e.occurred_at,
            metadata=e.meta,
        )
        for e in events
    ]
