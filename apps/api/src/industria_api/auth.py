"""Inscription, vérification d'e-mail, connexion, déconnexion, mot de passe oublié, profil."""

import uuid
from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, Field, StringConstraints
from sqlalchemy import delete, select, text, update

from industria_api import audit
from industria_api.config import get_settings
from industria_api.db import set_tenant
from industria_api.deps import DB, CurrentAuth, client_ip, now
from industria_api.i18n import tr
from industria_api.mail import Email, get_mailer
from industria_api.security import (
    PASSWORD_MAX,
    PASSWORD_MIN,
    Role,
    hash_password,
    new_token,
    token_hash,
    verify_password,
)
from industria_api.tables import (
    AuthToken,
    Membership,
    Organization,
    User,
    UserSession,
    new_id,
)

router = APIRouter(prefix="/api", tags=["auth"])

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Password = Annotated[str, Field(min_length=PASSWORD_MIN, max_length=PASSWORD_MAX)]
Token = Annotated[str, Field(min_length=20, max_length=100)]

ACCEPTED = {"detail": "Si l'adresse est valide, un e-mail vient d'être envoyé."}
INVALID_LINK = HTTPException(
    status.HTTP_400_BAD_REQUEST, "Ce lien est invalide ou a expiré. Demandez-en un nouveau."
)


class SignupIn(BaseModel):
    email: EmailStr
    password: Password
    name: Name
    organization_name: Name


class LoginIn(BaseModel):
    email: EmailStr
    password: Annotated[str, Field(max_length=PASSWORD_MAX)]


class TokenIn(BaseModel):
    token: Token


class ResetRequestIn(BaseModel):
    email: EmailStr


class ResetConfirmIn(BaseModel):
    token: Token
    password: Password


class MembershipOut(BaseModel):
    organization_id: uuid.UUID
    organization_name: str
    role: Role


class MeOut(BaseModel):
    id: uuid.UUID
    email: str
    name: str
    locale: str
    unit_system: str
    active_organization_id: uuid.UUID | None
    memberships: list[MembershipOut]


class ProfileIn(BaseModel):
    name: Name | None = None
    locale: Literal["fr", "en"] | None = None
    unit_system: Literal["si", "imperial"] | None = None


class ActiveOrgIn(BaseModel):
    organization_id: uuid.UUID


def _issue_token(db: DB, user: User, purpose: str, minutes: int) -> str:
    # Un nouveau lien invalide les précédents de même usage.
    db.execute(
        update(AuthToken)
        .where(AuthToken.user_id == user.id, AuthToken.purpose == purpose)
        .where(AuthToken.used_at.is_(None))
        .values(used_at=now())
    )
    token, digest = new_token()
    db.add(
        AuthToken(
            user_id=user.id,
            purpose=purpose,
            token_hash=digest,
            expires_at=now() + timedelta(minutes=minutes),
        )
    )
    return token


def _consume_token(db: DB, token: str, purpose: str) -> User:
    row = db.execute(
        select(AuthToken, User)
        .join(User, User.id == AuthToken.user_id)
        .where(
            AuthToken.token_hash == token_hash(token),
            AuthToken.purpose == purpose,
            AuthToken.used_at.is_(None),
            AuthToken.expires_at > now(),
        )
        .with_for_update()
    ).one_or_none()
    if row is None:
        raise INVALID_LINK
    auth_token, user = row
    auth_token.used_at = now()
    return user


def _send_verification(db: DB, user: User) -> None:
    settings = get_settings()
    token = _issue_token(db, user, "verify_email", settings.verify_email_minutes)
    link = f"{settings.app_base_url}/verifier-email?token={token}"
    get_mailer().send(
        Email(
            user.email,
            tr("Confirmez votre adresse e-mail"),
            tr(f"Confirmez votre adresse : {link}"),
        )
    )


@router.post("/auth/signup", status_code=status.HTTP_202_ACCEPTED)
def signup(body: SignupIn, request: Request, db: DB) -> dict[str, str]:
    # Réponse identique que l'adresse soit connue ou non, et coût identique (hachage dans les
    # deux cas) : l'inscription ne révèle pas quels comptes existent.
    password_hash = hash_password(body.password)
    existing = db.scalar(select(User).where(User.email == body.email))
    if existing is not None:
        if existing.email_verified_at is None:
            _send_verification(db, existing)
        else:
            get_mailer().send(
                Email(
                    existing.email,
                    tr("Tentative d'inscription"),
                    tr(
                        "Un compte existe déjà avec cette adresse. Connectez-vous ou utilisez "
                        "« Mot de passe oublié »."
                    ),
                )
            )
        return ACCEPTED

    user = User(id=new_id(), email=body.email, name=body.name, password_hash=password_hash)
    org = Organization(id=new_id(), name=body.organization_name)
    db.add(user)
    db.flush()
    set_tenant(db, user_id=user.id, org_id=org.id)
    db.add(org)
    db.flush()
    db.add(Membership(organization_id=org.id, user_id=user.id, role=Role.OWNER))
    audit.record(db, "auth.signup", org_id=org.id, actor=user.id, ip=client_ip(request))
    _send_verification(db, user)
    return ACCEPTED


@router.post("/auth/verify-email", status_code=status.HTTP_204_NO_CONTENT)
def verify_email(body: TokenIn, request: Request, db: DB) -> None:
    user = _consume_token(db, body.token, "verify_email")
    user.email_verified_at = user.email_verified_at or now()
    audit.record(db, "auth.email_verified", actor=user.id, ip=client_ip(request))


@router.post("/auth/login", status_code=status.HTTP_204_NO_CONTENT)
def login(body: LoginIn, request: Request, response: Response, db: DB) -> None:
    settings = get_settings()
    ip = client_ip(request)
    since = now() - timedelta(minutes=settings.login_window_minutes)
    by_email, by_ip = db.execute(
        text("SELECT by_email, by_ip FROM login_failures(:e, :ip, :since)"),
        {"e": body.email, "ip": ip, "since": since},
    ).one()
    # La limite par IP est plus large : plusieurs utilisateurs peuvent partager une adresse.
    if by_email >= settings.login_max_failures or by_ip >= 4 * settings.login_max_failures:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Trop de tentatives. Réessayez dans quelques minutes.",
            headers={"Retry-After": str(settings.login_window_minutes * 60)},
        )

    user = db.scalar(select(User).where(User.email == body.email))
    if not verify_password(user.password_hash if user else None, body.password) or user is None:
        audit.record(db, "auth.login_failed", subject=body.email, ip=ip)
        db.commit()  # l'échec doit compter même si la requête se termine en erreur
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "E-mail ou mot de passe incorrect.")
    if user.email_verified_at is None:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Adresse e-mail non vérifiée. Utilisez le lien reçu, ou réinscrivez-vous pour en "
            "recevoir un nouveau.",
        )

    set_tenant(db, user_id=user.id, org_id=None)
    first_org = db.scalar(
        select(Membership.organization_id)
        .where(Membership.user_id == user.id)
        .order_by(Membership.created_at)
        .limit(1)
    )
    token, digest = new_token()
    moment = now()
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=digest,
            active_org_id=first_org,
            last_seen_at=moment,
            expires_at=moment + timedelta(days=settings.session_absolute_days),
            ip=ip,
            user_agent=(request.headers.get("user-agent") or "")[:400],
        )
    )
    audit.record(db, "auth.login", actor=user.id, ip=ip)
    response.set_cookie(
        settings.session_cookie_name,
        token,
        max_age=settings.session_absolute_days * 86400,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(auth: CurrentAuth, response: Response) -> None:
    auth.db.delete(auth.session)
    response.delete_cookie(get_settings().session_cookie_name, path="/")


@router.post("/auth/password-reset/request", status_code=status.HTTP_202_ACCEPTED)
def password_reset_request(body: ResetRequestIn, request: Request, db: DB) -> dict[str, str]:
    settings = get_settings()
    user = db.scalar(select(User).where(User.email == body.email))
    if user is not None:
        token = _issue_token(db, user, "reset_password", settings.reset_password_minutes)
        link = f"{settings.app_base_url}/nouveau-mot-de-passe?token={token}"
        get_mailer().send(
            Email(
                user.email,
                tr("Réinitialisation du mot de passe"),
                tr(
                    f"Lien valable {settings.reset_password_minutes} minutes : {link}\n"
                    "Si vous n'êtes pas à l'origine de cette demande, ignorez ce message."
                ),
            )
        )
        audit.record(db, "auth.password_reset_requested", actor=user.id, ip=client_ip(request))
    return ACCEPTED


@router.post("/auth/password-reset/confirm", status_code=status.HTTP_204_NO_CONTENT)
def password_reset_confirm(body: ResetConfirmIn, request: Request, db: DB) -> None:
    user = _consume_token(db, body.token, "reset_password")
    user.password_hash = hash_password(body.password)
    user.email_verified_at = user.email_verified_at or now()  # le lien prouve l'accès à l'adresse
    db.execute(delete(UserSession).where(UserSession.user_id == user.id))  # toutes les sessions
    audit.record(db, "auth.password_reset", actor=user.id, ip=client_ip(request))


def _me(auth: CurrentAuth) -> MeOut:
    rows = auth.db.execute(
        select(Membership.organization_id, Organization.name, Membership.role)
        .join(Organization, Organization.id == Membership.organization_id)
        .where(Membership.user_id == auth.user.id)
        .order_by(Membership.created_at)
    ).all()
    return MeOut(
        id=auth.user.id,
        email=auth.user.email,
        name=auth.user.name,
        locale=auth.user.locale,
        unit_system=auth.user.unit_system,
        active_organization_id=auth.session.active_org_id,
        memberships=[
            MembershipOut(organization_id=o, organization_name=n, role=Role(r)) for o, n, r in rows
        ],
    )


@router.get("/me")
def me(auth: CurrentAuth) -> MeOut:
    return _me(auth)


@router.patch("/me")
def update_profile(body: ProfileIn, auth: CurrentAuth) -> MeOut:
    for field, value in body.model_dump(exclude_none=True).items():
        setattr(auth.user, field, value)
    return _me(auth)


@router.post("/me/active-organization")
def set_active_organization(body: ActiveOrgIn, auth: CurrentAuth) -> MeOut:
    member = auth.db.scalar(
        select(Membership.role).where(
            Membership.organization_id == body.organization_id,
            Membership.user_id == auth.user.id,
        )
    )
    if member is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation introuvable.")
    auth.session.active_org_id = body.organization_id
    return _me(auth)
