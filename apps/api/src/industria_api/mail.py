"""Envoi des e-mails transactionnels.

shortcut: en développement, les e-mails sont seulement journalisés ; brancher un fournisseur
SMTP/API (hébergé en UE) avant toute mise en ligne.
"""

import json
import logging
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Protocol

from industria_api.config import get_settings

log = logging.getLogger("industria.mail")


@dataclass(frozen=True)
class Email:
    to: str
    subject: str
    body: str


class Mailer(Protocol):
    def send(self, email: Email) -> None: ...


class LogMailer:
    def send(self, email: Email) -> None:
        # WARNING pour être visible dans la console uvicorn (niveau par défaut).
        log.warning("E-mail à %s : %s\n%s", email.to, email.subject, email.body)


class OutboxMailer(LogMailer):
    """Journalise et dépose chaque e-mail dans un dossier (tests de bout en bout uniquement)."""

    def __init__(self, folder: str) -> None:
        self.folder = Path(folder)

    def send(self, email: Email) -> None:
        super().send(email)
        self.folder.mkdir(parents=True, exist_ok=True)
        name = f"{time.time_ns()}.json"
        (self.folder / name).write_text(json.dumps(asdict(email)), encoding="utf-8")


_mailer: Mailer | None = None


def get_mailer() -> Mailer:
    global _mailer  # choisi une fois, d'après la configuration
    if _mailer is None:
        outbox = get_settings().mail_outbox
        _mailer = OutboxMailer(outbox) if outbox else LogMailer()
    return _mailer
