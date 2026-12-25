"""Traduction des messages de l'API, au moment où ils sortent vers l'utilisateur.

Le code écrit ses messages en français. tr() les traduit dans la langue de la requête
(en-tête Accept-Language, envoyé par le site) grâce au catalogue industria_api.messages_en :
une entrée par texte, ou par modèle de texte dont les parties variables s'écrivent {}.
Les parties variables sont traduites à leur tour : un message composé
(« Calcul impossible : {} » avec la liste des problèmes) est traduit en entier.
tests/test_i18n.py vérifie que chaque texte français du code a son entrée.
"""

import re
from contextvars import ContextVar
from functools import cache
from typing import Any

from industria_api.messages_en import CATALOG

LOCALE: ContextVar[str] = ContextVar("locale", default="fr")


def locale_from(accept_language: str | None) -> str:
    """Première langue connue de l'en-tête Accept-Language ; le français par défaut."""
    for part in (accept_language or "").split(","):
        tag = part.strip()[:2].lower()
        if tag in ("fr", "en"):
            return tag
    return "fr"


@cache
def _templates() -> list[tuple[re.Pattern[str], str]]:
    """Modèles du catalogue, les plus longs d'abord (le plus spécifique l'emporte)."""
    out = []
    for fr, en in CATALOG.items():
        if "{}" not in fr:
            continue
        literal = [re.escape(p.replace("{{", "{").replace("}}", "}")) for p in fr.split("{}")]
        out.append((re.compile("^" + "(.+?)".join(literal) + "$", re.S), en))
    return sorted(out, key=lambda t: -len(t[0].pattern))


def _english(text: str) -> str:
    if text in CATALOG:
        return CATALOG[text]
    for pattern, en in _templates():
        m = pattern.match(text)
        if m:
            return en.format(*(_english(g) for g in m.groups()))
    # Listes de problèmes jointes par ligne ou par « ; » : chaque élément à part.
    for sep in ("\n", "; "):
        if sep in text:
            return sep.join(_english(p) for p in text.split(sep))
    return text


def tr(text: str) -> str:
    """Texte dans la langue de la requête en cours (inchangé en français)."""
    return _english(text) if LOCALE.get() == "en" else text


def tr_any(value: Any) -> Any:
    """tr() appliqué aux chaînes d'une structure (détail d'erreur, liste de problèmes)."""
    if isinstance(value, str):
        return tr(value)
    if isinstance(value, list):
        return [tr_any(v) for v in value]
    if isinstance(value, dict):
        return {k: tr_any(v) for k, v in value.items()}
    return value
