"""Journal d'audit en ajout seul (le rôle applicatif n'a ni UPDATE ni DELETE sur la table)."""

import uuid
from typing import Any

from sqlalchemy.orm import Session

from industria_api.tables import AuditEvent


def record(
    db: Session,
    action: str,
    *,
    org_id: uuid.UUID | None = None,
    actor: uuid.UUID | None = None,
    target_type: str | None = None,
    target_id: object = None,
    subject: str | None = None,
    ip: str | None = None,
    **meta: Any,
) -> None:
    db.add(
        AuditEvent(
            organization_id=org_id,
            actor_user_id=actor,
            action=action,
            target_type=target_type,
            target_id=str(target_id) if target_id is not None else None,
            subject=subject,
            ip=ip,
            meta=meta,
        )
    )
