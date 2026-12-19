"""Accès PostgreSQL. L'application se connecte avec un rôle sans BYPASSRLS : chaque transaction
déclare l'utilisateur et l'organisation courants, que les politiques RLS utilisent."""

import uuid
from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from industria_api.config import get_settings


@lru_cache
def get_engine() -> Engine:
    return create_engine(get_settings().database_url, pool_pre_ping=True)


def open_session() -> Session:
    return sessionmaker(get_engine(), expire_on_commit=False)()


def set_tenant(db: Session, *, user_id: uuid.UUID | None, org_id: uuid.UUID | None) -> None:
    """Contexte RLS de la transaction en cours (SET LOCAL : effacé au commit ou au rollback)."""
    db.execute(
        text("SELECT set_config('app.user_id', :u, true), set_config('app.org_id', :o, true)"),
        {"u": str(user_id) if user_id else "", "o": str(org_id) if org_id else ""},
    )


def get_db() -> Iterator[Session]:
    db = open_session()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
