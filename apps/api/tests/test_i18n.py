"""Traduction anglaise des messages du serveur (industria_api.i18n)."""

import ast
import re
from collections.abc import Iterator
from pathlib import Path

from fastapi.testclient import TestClient
from industria_api.i18n import LOCALE, locale_from, tr
from industria_api.main import app
from industria_api.messages_en import CATALOG

ROOT = Path(__file__).resolve().parents[3]
SOURCES = [ROOT / "apps/api/src", ROOT / "packages/sim-core/src", ROOT / "packages/engine-fem/src"]
# Marques d'un texte français destiné à quelqu'un (accents, « : », phrase en minuscules…).
FRENCH = re.compile(
    r"[éèàêçùâîôûœÉÈÀ«»]| : | \?$| !$|^[A-ZÉ][a-zé]+ [a-zé]|[a-zé]{3,} [a-zé]{2,} [a-zé]{2,}"
    r"|^(?=.* )[^<]*[a-zé]\.$"
)
# Textes français qui ne sont pas des messages : préfixe de Pydantic retiré, morceaux de
# noms de séries (identifiants des résultats, comparés aux colonnes des mesures).
NOT_MESSAGES = {"Value error, ", "intérieur", "extérieur"}
LOG_CALLS = {"debug", "info", "warning", "error", "exception", "critical"}


def _template(node: ast.JoinedStr) -> str:
    return "".join(
        str(v.value).replace("{", "{{").replace("}", "}}") if isinstance(v, ast.Constant) else "{}"
        for v in node.values
    )


def _texts(path: Path) -> Iterator[str]:
    """Textes français du fichier, hors docstrings et journaux ; f-strings en modèles {}."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    skip: set[int] = set()
    for n in ast.walk(tree):
        body = getattr(n, "body", None)
        scoped = (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
        if isinstance(n, scoped) and body:
            if isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                skip.add(id(body[0].value))
        if (
            isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute)
            and n.func.attr in LOG_CALLS
            and isinstance(n.func.value, ast.Name)
            and n.func.value.id in {"log", "logger", "logging"}
        ):
            skip.update(id(a) for a in ast.walk(n))
        if isinstance(n, ast.JoinedStr):
            skip.update(id(v) for v in n.values if isinstance(v, ast.Constant))
        # Tout ce qui passe par tr() doit être au catalogue, même sans marque du français.
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "tr":
            arg = n.args[0] if n.args else None
            if isinstance(arg, ast.JoinedStr):
                yield _template(arg)
            elif isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                yield arg.value.replace("{", "{{").replace("}", "}}")
    for n in ast.walk(tree):
        if id(n) in skip:
            continue
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            text = n.value.replace("{", "{{").replace("}", "}}")
        elif isinstance(n, ast.JoinedStr):
            text = _template(n)
        else:
            continue
        if FRENCH.search(text) and not re.fullmatch(r"(\{\}[ :=,.]*)+", text):
            yield text


def test_every_french_message_has_an_english_translation() -> None:
    missing = {
        f"{p.relative_to(ROOT)}: {text!r}"
        for src in SOURCES
        for p in src.rglob("*.py")
        if p.name not in ("messages_en.py", "copilot_prompts.py")  # catalogue ; textes du modèle
        for text in _texts(p)
        if text not in CATALOG and text not in NOT_MESSAGES
    }
    assert not missing, "Ajouter à messages_en.CATALOG :\n" + "\n".join(sorted(missing))


def test_translations_keep_the_inserted_values() -> None:
    assert [fr for fr, en in CATALOG.items() if fr.count("{}") != en.count("{}")] == []


def test_tr_translates_templates_and_lists_only_in_english() -> None:
    message = "Calcul impossible : horizon : unité « kg » n'est pas une durée; valeur non finie"
    token = LOCALE.set("en")
    try:
        assert tr(message) == (
            "Calculation impossible: horizon: unit “kg” is not a duration; non-finite value"
        )
        assert tr("texte absent du catalogue") == "texte absent du catalogue"
    finally:
        LOCALE.reset(token)
    assert tr(message) == message


def test_accept_language_selects_the_language() -> None:
    assert locale_from("en-GB,en;q=0.9") == "en"
    assert locale_from("de-DE,fr;q=0.8") == "fr"
    assert locale_from(None) == "fr"
    client = TestClient(app)
    english = client.get("/api/me", headers={"Accept-Language": "en"})
    assert english.status_code == 401
    assert english.json()["detail"] == "Authentication required."
    assert client.get("/api/me").json()["detail"] == "Authentification requise."
    client.cookies.set("lang", "en")  # choix du site, prioritaire sur le navigateur
    picked = client.get("/api/me", headers={"Accept-Language": "fr"})
    assert picked.json()["detail"] == "Authentication required."
