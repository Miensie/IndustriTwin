"""Authentification par session et contrôle des permissions, vérifiés à chaque requête."""

import ipaddress
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from industria_api.config import get_settings
from industria_api.db import get_db, set_tenant
from industria_api.security import ROLE_PERMISSIONS, Permission, Role, token_hash
from industria_api.tables import Membership, User, UserSession

# scope="function" : commit AVANT l'envoi de la réponse. Par défaut (« request »), FastAPI valide
# après : le client qui enchaîne vite (création puis lecture) ne voit pas encore la ligne (404).
DB = Annotated[Session, Depends(get_db, scope="function")]

NOT_AUTHENTICATED = HTTPException(status.HTTP_401_UNAUTHORIZED, "Authentification requise.")


def now() -> datetime:
    return datetime.now(UTC)


def client_ip(request: Request) -> str | None:
    # shortcut: adresse de la connexion directe ; derrière un proxy, lire l'en-tête de confiance
    # (X-Forwarded-For réécrit par le proxy) au déploiement.
    host = request.client.host if request.client else None
    try:
        return str(ipaddress.ip_address(host)) if host else None
    except ValueError:
        return None  # socket Unix, client de test… : pas d'adresse IP à journaliser


@dataclass
class Auth:
    db: Session
    user: User
    session: UserSession


def current_auth(request: Request, db: DB) -> Auth:
    settings = get_settings()
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        raise NOT_AUTHENTICATED
    moment = now()
    row = db.execute(
        select(UserSession, User)
        .join(User, User.id == UserSession.user_id)
        .where(
            UserSession.token_hash == token_hash(token),
            UserSession.expires_at > moment,
            UserSession.last_seen_at > moment - timedelta(days=settings.session_idle_days),
        )
    ).one_or_none()
    if row is None:
        raise NOT_AUTHENTICATED
    session, user = row
    if moment - session.last_seen_at > timedelta(minutes=1):
        session.last_seen_at = moment
    set_tenant(db, user_id=user.id, org_id=None)
    return Auth(db, user, session)


CurrentAuth = Annotated[Auth, Depends(current_auth)]


@dataclass
class OrgContext(Auth):
    org_id: uuid.UUID
    role: Role

    def can(self, permission: Permission) -> bool:
        return permission in ROLE_PERMISSIONS[self.role]


def require(permission: Permission) -> Callable[[Auth], OrgContext]:
    """Dépendance : organisation active, appartenance et permission vérifiées côté serveur."""

    def dependency(auth: CurrentAuth) -> OrgContext:
        org_id = auth.session.active_org_id
        if org_id is None:
            raise HTTPException(status.HTTP_409_CONFLICT, "Aucune organisation active.")
        set_tenant(auth.db, user_id=auth.user.id, org_id=org_id)
        role = auth.db.scalar(
            select(Membership.role).where(
                Membership.organization_id == org_id, Membership.user_id == auth.user.id
            )
        )
        if role is None:
            raise HTTPException(status.HTTP_409_CONFLICT, "Aucune organisation active.")
        ctx = OrgContext(auth.db, auth.user, auth.session, org_id, Role(role))
        if not ctx.can(permission):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Votre rôle ne permet pas cette action.")
        return ctx

    return dependency
