"""Envoi des e-mails transactionnels.

shortcut: en développement, les e-mails sont seulement journalisés ; brancher un fournisseur
SMTP/API (hébergé en UE) avant toute mise en ligne.
"""

import logging
from dataclasses import dataclass
from typing import Protocol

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


_mailer: Mailer = LogMailer()


def get_mailer() -> Mailer:
    return _mailer
