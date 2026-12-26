"""Copilote (tranche 1.10a, docs/v2-simulation/06) : le modèle de langage propose, le code vérifie,
l'ingénieur décide.

Le modèle n'agit que par les outils ci-dessous, avec les permissions de l'utilisateur (un outil
hors de son rôle ne lui est pas proposé). Chaque appel est journalisé dans agent_actions.
Garde-fous déterministes :
- une valeur de source « user » écrite par le copilote doit figurer dans les messages de
  l'utilisateur (ou dans la version précédente) ; « material_db » et « dataset » lui sont
  fermées tant qu'il n'a pas d'outil pour les lire ; il ne valide jamais une hypothèse ;
- un run ne part qu'après un clic de l'utilisateur (action « pending », puis /confirm) ;
- chaque nombre de la réponse doit provenir de l'utilisateur ou d'un résultat d'outil : les
  autres sont rendus dans « unsourced », que l'interface signale.
"""

import json
import logging
import math
import re
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime
from typing import Annotated, Any, Literal

import numpy as np
from engine_fem.study import FemStudy
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from sim_core.contract import UNITS
from sim_core.spec import ModelSpec
from sqlalchemy import func, select

from industria_api import library, projects, studies
from industria_api.config import get_settings
from industria_api.copilot_prompts import LANGUAGE, SYSTEM
from industria_api.copilot_prompts import TOOLS as DESCRIPTIONS
from industria_api.deps import OrgContext, now, require
from industria_api.i18n import LOCALE
from industria_api.security import Permission
from industria_api.tables import AgentAction, Conversation

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/copilot", tags=["copilot"])
Viewer = Annotated[OrgContext, Depends(require(Permission.VIEW))]
Runner = Annotated[OrgContext, Depends(require(Permission.RUN_SIMULATIONS))]

# --- Passerelle vers le modèle de langage ------------------------------------------------------

LLM = Callable[[str, list[dict[str, Any]], list[dict[str, Any]]], dict[str, Any]]


MAX_WAIT_S = 60.0  # attente maximale demandée par le fournisseur avant un nouvel essai
RETRIES = 3


def _post(url: str, headers: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
    """Appel JSON au fournisseur du modèle ; limite par minute ou surcharge : attend et réessaie."""
    request = urllib.request.Request(  # noqa: S310  # adresse de la configuration du serveur
        url,
        data=json.dumps(body).encode(),
        headers={"content-type": "application/json", **headers},
        method="POST",
    )
    for attempt in range(RETRIES + 1):
        try:
            with urllib.request.urlopen(request, timeout=300) as response:  # noqa: S310
                reply: dict[str, Any] = json.load(response)
                return reply
        except urllib.error.HTTPError as e:
            error = e.read().decode(errors="replace")
            log.warning("copilote : HTTP %s : %s", e.code, error[:1000])
            # Quota du jour épuisé (offre gratuite de Google) : attendre ne sert à rien.
            if e.code in (429, 500, 503, 529) and "PerDay" not in error and attempt < RETRIES:
                asked = re.search(r'"retryDelay":\s*"([\d.]+)s"', error)
                delay = float(asked.group(1)) + 1 if asked else 5.0 * 2**attempt
                if delay <= MAX_WAIT_S:
                    time.sleep(delay)
                    continue
            if e.code == 429:
                raise HTTPException(
                    status.HTTP_429_TOO_MANY_REQUESTS,
                    "Quota du modèle de langage atteint. Réessayez plus tard.",
                ) from e
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            log.warning("copilote : %s", e)
        break
    raise HTTPException(
        status.HTTP_502_BAD_GATEWAY, "Le copilote ne répond pas. Réessayez dans un instant."
    )


def anthropic_llm(
    system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
) -> dict[str, Any]:
    """Un appel à l'API Messages d'Anthropic. Deux points de cache : les outils et la consigne
    (identiques à chaque appel), puis la conversation (relue à chaque étape)."""
    s = get_settings()
    # Une conversation commencée avec Gemini porte ses signatures, refusées ici.
    messages = [
        {**m, "content": [{k: v for k, v in b.items() if k != SIGNATURE} for b in m["content"]]}
        for m in messages
    ]
    messages[-1]["content"][-1]["cache_control"] = {"type": "ephemeral"}
    return _post(
        s.anthropic_url,
        {"x-api-key": s.anthropic_api_key or "", "anthropic-version": "2026-10-21"},
        {
            "model": s.copilot_model,
            "max_tokens": 16000,  # réflexion du modèle comprise
            "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            "tools": tools,
            "messages": messages,
        },
    )


SIGNATURE = "gemini_signature"  # thoughtSignature : à rendre telle quelle, sinon erreur 400


def _gemini_parts(content: list[dict[str, Any]], names: dict[str, str]) -> list[dict[str, Any]]:
    """Blocs d'un message enregistré (format d'Anthropic) → parts de Gemini. names : outil de
    chaque appel, complété au passage (une réponse d'outil doit le rappeler)."""
    parts: list[dict[str, Any]] = []
    for b in content:
        if b["type"] == "text":
            part: dict[str, Any] = {"text": b["text"]}
        elif b["type"] == "tool_use":
            names[b["id"]] = b["name"]
            part = {"functionCall": {"id": b["id"], "name": b["name"], "args": b["input"]}}
        elif b["type"] == "tool_result":
            # Résultat laissé en texte JSON : Gemini donne un sens spécial aux clés « $ref », que
            # contient le schéma des études.
            key = "error" if b.get("is_error") else "result"
            call = {"id": b["tool_use_id"], "name": names[b["tool_use_id"]]}
            part = {"functionResponse": {**call, "response": {key: b["content"]}}}
        else:
            continue  # réflexion d'un autre fournisseur
        if SIGNATURE in b:
            part["thoughtSignature"] = b[SIGNATURE]
        parts.append(part)
    return parts


def gemini_llm(
    system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
) -> dict[str, Any]:
    """Un appel à l'API Gemini (generateContent), traduit depuis et vers le format des messages
    enregistrés, celui d'Anthropic."""
    s = get_settings()
    names: dict[str, str] = {}
    reply = _post(
        f"{s.gemini_url}/{s.copilot_model}:generateContent",
        {"x-goog-api-key": s.gemini_api_key or ""},
        {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [
                {
                    "role": "model" if m["role"] == "assistant" else "user",
                    "parts": _gemini_parts(m["content"], names),
                }
                for m in messages
            ],
            "tools": [
                {
                    "functionDeclarations": [
                        {
                            "name": t["name"],
                            "description": t["description"],
                            "parametersJsonSchema": t["input_schema"],
                        }
                        for t in tools
                    ]
                }
            ],
            "generationConfig": {"maxOutputTokens": 32000},  # réflexion du modèle comprise
        },
    )
    candidate = (reply.get("candidates") or [{}])[0]
    content: list[dict[str, Any]] = []
    for part in candidate.get("content", {}).get("parts", []):
        if part.get("thought"):
            continue
        if "functionCall" in part:
            call = part["functionCall"]
            block = {
                "type": "tool_use",
                "id": call.get("id") or f"call_{uuid.uuid4().hex}",
                "name": call["name"],
                "input": call.get("args") or {},
            }
        elif part.get("text"):
            block = {"type": "text", "text": part["text"]}
        else:
            continue
        if "thoughtSignature" in part:
            block[SIGNATURE] = part["thoughtSignature"]
        content.append(block)
    if not content:  # blocage, appel d'outil mal formé, limite de longueur
        log.warning(
            "copilote : réponse vide : %s %s",
            candidate.get("finishReason"),
            reply.get("promptFeedback"),
        )
    usage = reply.get("usageMetadata", {})
    cached = usage.get("cachedContentTokenCount", 0)
    return {
        "content": content,
        "usage": {
            "input_tokens": usage.get("promptTokenCount", 0) - cached,
            "cache_read_input_tokens": cached,
            "output_tokens": usage.get("candidatesTokenCount", 0)
            + usage.get("thoughtsTokenCount", 0),
        },
    }


def get_llm() -> LLM:
    """Fournisseur choisi par le nom du modèle (COPILOT_MODEL)."""
    s = get_settings()
    gemini = s.copilot_model.startswith("gemini")
    if not (s.gemini_api_key if gemini else s.anthropic_api_key):
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Copilote non configuré sur ce serveur."
        )
    return gemini_llm if gemini else anthropic_llm


# --- Garde-fous sur les nombres ----------------------------------------------------------------

# Identifiants (complets ou abrégés à 8 caractères, « run 0194a3b2 ») : pas des nombres.
_ID = re.compile(r"\b0[0-9a-f]{7}(?:(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})?\b", re.I)
_SUPERSCRIPT = re.compile("[⁻⁰¹²³⁴⁵⁶⁷⁸⁹]+")
_NORMAL = str.maketrans("⁻⁰¹²³⁴⁵⁶⁷⁸⁹", "-0123456789")
_NUMBER = re.compile(
    r"(?<![\w.,^])(?:10\^-?\d+|"  # 10^-3
    r"-?(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d+)(?:[.,]\d+)?"  # 1 200 ; 0,01
    r"(?:e[-+]?\d+|\s*[×x·*]\s*10(?:\^|(?=-))-?\d+)?)(?!\d)",  # 1e-4 ; 1,2x10^-4
    re.I,
)
# Unité écrite juste après un nombre ; exposants d'un chiffre (texte libre analysé par pint).
_FACTOR = r"[°A-Za-zµμΩ]+(?:(?:\^|\*\*)?-?\d)?"
_UNIT = re.compile(rf"\s?((?:1/)?\(?{_FACTOR}(?:[/·*]\(?{_FACTOR}\)?)*)")
_FRENCH_UNITS = {"seconde": "s", "secondes": "s", "heure": "h", "heures": "h"} | {
    "jour": "day",
    "jours": "day",
}


def _plain(text: str) -> str:
    text = _SUPERSCRIPT.sub(lambda m: "^" + m.group().translate(_NORMAL), text)
    return _ID.sub(" ", text.replace("\u2212", "-"))


def _parse(token: str) -> tuple[float, float]:
    """Valeur et demi-pas d'arrondi d'un nombre tel qu'il est écrit."""
    plain = re.sub(r"[ \u00a0\u202f]", "", token.lower()).replace(",", ".")
    plain = re.sub(r"[×x·*]10\^?", "e", plain)
    if plain.startswith("10^"):
        plain = "1e" + plain[3:]
    mantissa, _, exponent = plain.partition("e")
    decimals = len(mantissa.partition(".")[2])
    return float(plain), 0.5 * 10.0 ** (int(exponent or 0) - decimals)


def numbers(text: str) -> list[tuple[str, float, float]]:
    """(texte, valeur, demi-pas d'arrondi) de chaque nombre écrit."""
    return [(m.group(), *_parse(m.group())) for m in _NUMBER.finditer(_plain(text))]


Stated = tuple[float, str]  # valeur et unité écrites par l'utilisateur (« » si non reconnue)


def stated(text: str) -> list[Stated]:
    text = _plain(text)
    out = []
    for m in _NUMBER.finditer(text):
        unit = _UNIT.match(text, m.end())
        name = unit.group(1) if unit else ""
        name = _FRENCH_UNITS.get(name, name).replace("°", "deg").replace("·", "*")
        name = re.sub(r"(?<=[A-Za-zµμΩ])\^?(-?\d)", r"**\1", name)
        out.append((_parse(m.group())[0], name))
    return out


def unsourced(text: str, pool: list[float]) -> list[str]:
    """Nombres de la réponse absents de l'ensemble connu, même arrondis comme ils sont écrits.
    Les petits entiers (énumérations, « 3 hypothèses ») ne sont pas vérifiés."""
    bad = []
    for token, value, half_step in numbers(text):
        if value.is_integer() and abs(value) <= 10:
            continue
        if not any(abs(value - s) <= half_step * (1 + 1e-9) for s in pool):
            bad.append(token)
    return bad


def _quantities(node: Any, path: str = "") -> Iterator[tuple[str, dict[str, Any]]]:
    """Grandeurs (valeur, unité, source) d'une spécification, avec leur chemin."""
    if isinstance(node, dict):
        if {"value", "unit", "source"} <= node.keys():
            yield path, node
            return
        for k, v in node.items():
            yield from _quantities(v, f"{path}.{k}" if path else str(k))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _quantities(v, f"{path}.{i}")


def _assumptions(node: Any) -> Iterator[dict[str, Any]]:
    if isinstance(node, dict):
        if {"text", "status"} <= node.keys():
            yield node
        for v in node.values():
            yield from _assumptions(v)
    elif isinstance(node, list):
        for v in node:
            yield from _assumptions(v)


def _in_unit(value: float, unit: str, target: str) -> float:
    """value convertie en target ; telle quelle si l'unité est absente ou sans rapport."""
    try:
        return float(UNITS.Quantity(value, unit).to(target).magnitude) if unit else value
    except Exception:  # pint : une classe d'erreur par cause (unité inconnue, dimension, syntaxe)
        return value


def _given(value: float, unit: str, pool: list[Stated]) -> bool:
    """La grandeur a été donnée, dans cette unité ou dans une autre de même dimension."""
    return any(
        math.isclose(value, _in_unit(x, u, unit), rel_tol=1e-6, abs_tol=1e-15) for x, u in pool
    )


def source_problems(
    spec: dict[str, Any], said: list[Stated], base: dict[str, Any] | None
) -> list[str]:
    """Règles du copilote sur les sources d'une spécification qu'il écrit (docs/06 §3-4).
    said : grandeurs des messages de l'utilisateur ; base : version précédente (valeurs et
    hypothèses déjà acceptées par l'ingénieur)."""
    kept = [(q["value"], q["unit"]) for _, q in _quantities(base) if q.get("source") == "user"]
    validated = {a["text"] for a in _assumptions(base) if a.get("status") == "validated"}
    problems = []
    for path, q in _quantities(spec):
        source = q.get("source")
        if source in ("material_db", "dataset"):
            problems.append(
                f"{path} : source « {source} » non disponible pour le copilote "
                "(utiliser « user », « assumption » ou « illustrative »)"
            )
        elif (
            source == "user"
            and isinstance(q.get("value"), int | float)
            and not (q["value"] == 0 and path.endswith("position"))  # centre ou bord : repère
            and not _given(float(q["value"]), str(q["unit"]), said + kept)
        ):
            problems.append(
                f"{path} : la valeur {q['value']} {q['unit']} ne figure pas dans les messages de "
                "l'utilisateur (source « user » : écrire la valeur et l'unité qu'il a données)"
            )
    for a in _assumptions(spec):
        if a.get("status") == "validated" and a.get("text") not in validated:
            problems.append(f"hypothèse « {a.get('text')} » : seul l'ingénieur peut la valider")
    # shortcut: les dimensions de géométrie (nombres sans source) ne sont pas vérifiées ;
    # à couvrir quand la géométrie aura ses grandeurs avec source.
    return problems


# --- Outils ------------------------------------------------------------------------------------


@dataclass
class Turn:
    ctx: OrgContext
    conversation: Conversation
    said: list[Stated]  # grandeurs écrites par l'utilisateur dans la conversation
    actions: list[AgentAction] = field(default_factory=list)


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Nothing(_Args):
    pass


class _Project(_Args):
    project_id: uuid.UUID


class _Study(_Args):
    study_id: uuid.UUID


class _Run(_Args):
    run_id: uuid.UUID


class _Kind(_Args):
    kind: Literal["model", "fem"]


class _Check(_Args):
    spec: dict[str, Any]
    study_id: uuid.UUID | None = None  # étude dont la spec révise la dernière version


class _NewStudy(_Args):
    project_id: uuid.UUID
    name: str
    spec: dict[str, Any]


class _NewVersion(_Args):
    study_id: uuid.UUID
    spec: dict[str, Any]
    comment: str = ""


class _NewScenario(_Args):
    study_version_id: uuid.UUID
    name: str
    overrides: dict[str, float] = {}


class _Series(_Args):
    run_id: uuid.UUID
    series: str
    at: Annotated[list[float], Field(min_length=1, max_length=50)]


class _Scenario(_Args):
    scenario_id: uuid.UUID


def _invalid(problems: list[str]) -> HTTPException:
    return HTTPException(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        {"message": "Entrées invalides.", "problems": problems},
    )


def _latest_spec(t: Turn, study_id: uuid.UUID) -> dict[str, Any] | None:
    return studies.get_study(study_id, t.ctx).latest_version.spec


def _checked(t: Turn, spec: dict[str, Any], base: dict[str, Any] | None) -> None:
    problems = source_problems(spec, t.said, base)
    if problems:
        raise _invalid(problems)
    studies._parse_spec(spec)


def _list_projects(t: Turn, _: _Nothing) -> Any:
    return [
        p.model_dump(mode="json", include={"id", "name", "sector"})
        for p in projects.list_projects(t.ctx)
    ]


def _list_studies(t: Turn, a: _Project) -> Any:
    return [
        {
            "id": str(s.id),
            "name": s.name,
            "model_id": s.model_id,
            "latest_version": {"id": str(s.latest_version.id), "number": s.latest_version.number},
        }
        for s in studies.list_studies(a.project_id, t.ctx)
    ]


def _get_study(t: Turn, a: _Study) -> Any:
    return studies.get_study(a.study_id, t.ctx).model_dump(mode="json")


def _library(_t: Turn, _: _Nothing) -> Any:
    return [c.model_dump(mode="json") for c in library.list_models()]


def _schema(_t: Turn, a: _Kind) -> Any:
    return (FemStudy if a.kind == "fem" else ModelSpec).model_json_schema()


def _check_spec(t: Turn, a: _Check) -> Any:
    _checked(t, a.spec, _latest_spec(t, a.study_id) if a.study_id else None)
    return {"ok": True}


def _create_study(t: Turn, a: _NewStudy) -> Any:
    _checked(t, a.spec, None)
    s = studies.create_spec_study(
        a.project_id, studies.SpecStudyIn(name=a.name, spec=a.spec), t.ctx
    )
    return {"study_id": str(s.id), "version_id": str(s.latest_version.id)}


def _create_version(t: Turn, a: _NewVersion) -> Any:
    _checked(t, a.spec, _latest_spec(t, a.study_id))
    v = studies.create_spec_version(
        a.study_id, studies.SpecVersionIn(spec=a.spec, comment=a.comment), t.ctx
    )
    return {"version_id": str(v.id), "number": v.number}


def _create_scenario(t: Turn, a: _NewScenario) -> Any:
    spec = studies._version(t.ctx, a.study_version_id).spec
    units = {path: str(q["unit"]) for path, q in _quantities(spec)}
    problems = [
        f"{path} : la valeur {v} {units.get(path, '')} ne figure pas dans les messages de "
        "l'utilisateur"
        for path, v in a.overrides.items()
        if not _given(v, units.get(path, ""), t.said)
    ]
    if problems:
        raise _invalid(problems)
    s = studies.create_scenario(
        a.study_version_id, studies.ScenarioIn(name=a.name, overrides=a.overrides), t.ctx
    )
    return {"scenario_id": str(s.id)}


def _list_runs(t: Turn, a: _Study) -> Any:
    return [r.model_dump(mode="json") for r in studies.list_study_runs(a.study_id, t.ctx)[:20]]


def _axis(result: dict[str, Any]) -> tuple[str | None, list[float]]:
    for name in ("time_s", "position_m"):
        if result.get(name):
            return name, result[name]
    return None, []


def _get_run(t: Turn, a: _Run) -> Any:
    d = studies.get_run(a.run_id, t.ctx)
    result = d.result or {}
    axis, points = _axis(result)
    series = {}
    for name, values in result.get("series", {}).items():
        finite = [v for v in values if v is not None]
        if finite:
            series[name] = {
                "unit": result.get("units", {}).get(name, ""),
                "first": values[0],
                "last": values[-1],
                "min": min(finite),
                "max": max(finite),
                "points": len(values),
            }
    return {
        "id": str(d.id),
        "status": d.status,
        "error": d.error,
        "study": d.study_name,
        "scenario": d.scenario_name,
        "model_id": d.model_id,
        "confidence": d.confidence.model_dump(),
        "warnings": d.warnings,
        "solver_report": d.solver_report,
        "cpu_seconds": d.cpu_seconds,
        "outputs": result.get("outputs", {}),
        "axis": axis,
        "axis_range": [points[0], points[-1]] if points else None,
        "series": series,
    }


def _series_at(t: Turn, a: _Series) -> Any:
    result = studies.get_run(a.run_id, t.ctx).result or {}
    axis, points = _axis(result)
    values = result.get("series", {}).get(a.series)
    if values is None or axis is None or len(values) != len(points):
        raise _invalid([f"la série « {a.series} » n'existe pas dans les résultats du modèle"])
    if min(a.at) < points[0] or max(a.at) > points[-1]:
        raise _invalid([f"« {a.series} » : abscisses hors de [{points[0]}, {points[-1]}]"])
    ys = np.interp(a.at, points, [math.nan if v is None else v for v in values])
    return {
        "series": a.series,
        "unit": result.get("units", {}).get(a.series, ""),
        "axis": axis,
        "values": [[x, None if math.isnan(y) else float(y)] for x, y in zip(a.at, ys, strict=True)],
    }


def _start_run(t: Turn, a: _Scenario) -> Any:
    scenario = studies._scenario(t.ctx, a.scenario_id)
    version = studies._version(t.ctx, scenario.study_version_id)
    return {
        "message": "En attente de la confirmation de l'utilisateur.",
        "study": studies.get_study(version.study_id, t.ctx).name,
        "version": version.number,
        "scenario": scenario.name,
    }


@dataclass(frozen=True)
class Tool:
    permission: Permission
    args: type[_Args]
    run: Callable[[Turn, Any], Any]


TOOLS: dict[str, Tool] = {
    "list_projects": Tool(Permission.VIEW, _Nothing, _list_projects),
    "list_studies": Tool(Permission.VIEW, _Project, _list_studies),
    "get_study": Tool(Permission.VIEW, _Study, _get_study),
    "list_library_models": Tool(Permission.VIEW, _Nothing, _library),
    "spec_schema": Tool(Permission.VIEW, _Kind, _schema),
    "check_spec": Tool(Permission.VIEW, _Check, _check_spec),
    "create_spec_study": Tool(Permission.EDIT, _NewStudy, _create_study),
    "create_spec_version": Tool(Permission.EDIT, _NewVersion, _create_version),
    "create_scenario": Tool(Permission.EDIT, _NewScenario, _create_scenario),
    "list_runs": Tool(Permission.VIEW, _Study, _list_runs),
    "get_run": Tool(Permission.VIEW, _Run, _get_run),
    "series_at": Tool(Permission.VIEW, _Series, _series_at),
    "start_run": Tool(Permission.RUN_SIMULATIONS, _Scenario, _start_run),
}
CONFIRMED = {"start_run"}  # outils qui attendent un clic de l'utilisateur


def tool_schemas(ctx: OrgContext) -> list[dict[str, Any]]:
    return [
        {
            "name": name,
            "description": DESCRIPTIONS[name],
            "input_schema": t.args.model_json_schema(),
        }
        for name, t in TOOLS.items()
        if ctx.can(t.permission)
    ]


def _call(turn: Turn, block: dict[str, Any]) -> dict[str, Any]:
    """Exécute un appel d'outil du modèle, le journalise, rend le bloc tool_result."""
    name, raw = str(block.get("name")), block.get("input") or {}
    tool = TOOLS.get(name)
    state: str = "done"
    output: Any = None
    if tool is None or not turn.ctx.can(tool.permission):
        state, output = "error", {"error": "Votre rôle ne permet pas cette action."}
    else:
        try:
            output = tool.run(turn, tool.args.model_validate(raw))
        except ValidationError as e:
            state = "error"
            output = {
                "error": [f"{'.'.join(map(str, x['loc']))} : {x['msg']}" for x in e.errors()[:20]]
            }
        except HTTPException as e:
            state, output = "error", {"error": e.detail}
    action = AgentAction(
        id=uuid.uuid7(),
        organization_id=turn.ctx.org_id,
        conversation_id=turn.conversation.id,
        user_id=turn.ctx.user.id,
        tool=name,
        input=raw,
        output=output,
        status="pending" if name in CONFIRMED and state == "done" else state,
    )
    if action.status == "pending":
        action.output = output = {**output, "pending_action_id": str(action.id)}
    turn.ctx.db.add(action)
    turn.ctx.db.flush()
    turn.actions.append(action)
    return {
        "type": "tool_result",
        "tool_use_id": block.get("id"),
        "content": json.dumps(output, ensure_ascii=False, default=str),
        "is_error": state == "error",
    }


# --- Conversations -----------------------------------------------------------------------------

NOTE = "[Matprocess] "  # texte de la plateforme pour le modèle, masqué dans l'interface


def _add_user(messages: list[dict[str, Any]], blocks: list[dict[str, Any]]) -> None:
    """Ajoute au dernier message utilisateur s'il est le dernier (les rôles doivent alterner)."""
    if messages and messages[-1]["role"] == "user":
        messages[-1] = {"role": "user", "content": [*messages[-1]["content"], *blocks]}
    else:
        messages.append({"role": "user", "content": blocks})


def _texts(messages: list[dict[str, Any]], role: str, kind: str = "text") -> Iterator[str]:
    for m in messages:
        if m["role"] == role:
            for b in m["content"]:
                if b.get("type") == kind:
                    yield str(b.get("text" if kind == "text" else "content", ""))


def _conversation(ctx: OrgContext, conversation_id: uuid.UUID, lock: bool = False) -> Conversation:
    query = select(Conversation).where(
        Conversation.id == conversation_id,
        Conversation.organization_id == ctx.org_id,
        Conversation.user_id == ctx.user.id,
    )
    conversation = ctx.db.scalar(query.with_for_update() if lock else query)
    if conversation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation introuvable.")
    return conversation


class ConversationOut(BaseModel):
    id: uuid.UUID
    title: str
    updated_at: datetime


class ActionOut(BaseModel):
    id: uuid.UUID
    tool: str
    input: dict[str, Any]
    output: Any
    status: str
    created_at: datetime


class MessageOut(BaseModel):
    role: str
    text: str
    actions: list[ActionOut] = []  # outils appelés dans ce message
    unsourced: list[str] = []  # nombres qu'aucun message ni résultat ne justifie


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]


class MessageIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)]
    page: Annotated[str, StringConstraints(max_length=300)] = ""  # page ouverte, « /etudes/<id> »


def _summary(c: Conversation) -> ConversationOut:
    title = next(_texts(c.messages, "user"), "")
    return ConversationOut(id=c.id, title=title[:80], updated_at=c.updated_at)


def _action_out(a: AgentAction) -> ActionOut:
    return ActionOut.model_validate(a, from_attributes=True)


def _transcript(messages: list[dict[str, Any]], actions: list[AgentAction]) -> list[MessageOut]:
    """Conversation à afficher : le journal a une ligne par appel d'outil, dans l'ordre des
    appels, et une ligne « answer_check » après une réponse aux nombres non justifiés."""
    out = []
    queue = list(actions)
    for m in messages:
        blocks = m["content"]
        text = "\n".join(
            b["text"] for b in blocks if b.get("type") == "text" and not b["text"].startswith(NOTE)
        )
        calls = sum(b.get("type") == "tool_use" for b in blocks)
        done, queue = queue[:calls], queue[calls:]
        flagged: list[str] = []
        # Le contrôle porte sur un texte précis : une réponse sans défaut n'a pas de ligne.
        if queue and queue[0].tool == "answer_check" and queue[0].input["text"] == text:
            flagged = queue.pop(0).output["unsourced"]
        if text or done:
            out.append(
                MessageOut(
                    role=m["role"],
                    text=text,
                    actions=[_action_out(a) for a in done],
                    unsourced=flagged,
                )
            )
    return out


@router.post("/conversations", status_code=status.HTTP_201_CREATED)
def create_conversation(ctx: Viewer) -> ConversationOut:
    conversation = Conversation(
        id=uuid.uuid7(), organization_id=ctx.org_id, user_id=ctx.user.id, messages=[]
    )
    ctx.db.add(conversation)
    ctx.db.flush()
    return _summary(conversation)


@router.get("/conversations")
def list_conversations(ctx: Viewer) -> list[ConversationOut]:
    rows = ctx.db.scalars(
        select(Conversation)
        .where(
            Conversation.organization_id == ctx.org_id,
            Conversation.user_id == ctx.user.id,
            func.jsonb_array_length(Conversation.messages) > 0,  # premier message échoué
        )
        .order_by(Conversation.updated_at.desc())
        .limit(30)
    )
    return [_summary(c) for c in rows]


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: uuid.UUID, ctx: Viewer) -> ConversationDetail:
    c = _conversation(ctx, conversation_id)
    actions = ctx.db.scalars(
        select(AgentAction).where(AgentAction.conversation_id == c.id).order_by(AgentAction.id)
    )
    return ConversationDetail(
        **_summary(c).model_dump(), messages=_transcript(c.messages, list(actions))
    )


@router.post("/conversations/{conversation_id}/messages")
def send_message(
    conversation_id: uuid.UUID,
    body: MessageIn,
    ctx: Viewer,
    llm: Annotated[LLM, Depends(get_llm)],
) -> MessageOut:
    # shortcut: tour synchrone (pas de flux) et transaction ouverte pendant les appels au modèle ;
    # passer au flux (SSE) quand les tours deviendront longs.
    conversation = _conversation(ctx, conversation_id, lock=True)
    messages = list(conversation.messages)
    blocks = [{"type": "text", "text": body.text.removeprefix(NOTE)}]
    if body.page:
        blocks.append({"type": "text", "text": f"{NOTE}Page ouverte : {body.page}"})
    _add_user(messages, blocks)
    turn = Turn(ctx, conversation, [q for t in _texts(messages, "user") for q in stated(t)])
    system = SYSTEM.format(language=LANGUAGE[LOCALE.get()])
    tools = tool_schemas(ctx)
    final = ""
    for _ in range(get_settings().copilot_max_steps):
        reply = llm(system, messages, tools)
        usage = reply.get("usage", {})
        conversation.input_tokens += sum(
            int(usage.get(k) or 0)
            for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
        )
        conversation.output_tokens += int(usage.get("output_tokens", 0))
        content = reply.get("content", [])
        final = "\n".join(b["text"] for b in content if b.get("type") == "text")
        calls = [b for b in content if b.get("type") == "tool_use"]
        if not calls:
            if not final:  # refus, ou réponse coupée pendant la réflexion
                final = "Le copilote n'a pas pu terminer sa réponse. Reformulez votre demande."
                content = [{"type": "text", "text": final}]
            messages.append({"role": "assistant", "content": content})
            break
        messages.append({"role": "assistant", "content": content})
        messages.append({"role": "user", "content": [_call(turn, b) for b in calls]})
    else:
        final = "Limite d'étapes atteinte pour ce message. Écrivez « continue » pour poursuivre."
        messages.append({"role": "assistant", "content": [{"type": "text", "text": final}]})
    pool = [
        v
        for t in [*_texts(messages, "user"), *_texts(messages, "user", "tool_result")]
        for _, v, _ in numbers(t)
    ]
    flagged = unsourced(final, pool)
    if flagged:  # mesure du banc d'essai : réponses avec des nombres sans origine
        check = AgentAction(
            id=uuid.uuid7(),
            organization_id=ctx.org_id,
            conversation_id=conversation.id,
            user_id=ctx.user.id,
            tool="answer_check",
            input={"text": final},
            output={"unsourced": flagged},
            status="error",
        )
        ctx.db.add(check)
        turn.actions.append(check)
    conversation.messages = messages
    conversation.updated_at = now()
    ctx.db.flush()
    return MessageOut(
        role="assistant",
        text=final,
        actions=[_action_out(a) for a in turn.actions],
        unsourced=flagged,
    )


def _pending(ctx: OrgContext, action_id: uuid.UUID) -> AgentAction:
    action = ctx.db.scalar(
        select(AgentAction)
        .where(
            AgentAction.id == action_id,
            AgentAction.organization_id == ctx.org_id,
            AgentAction.user_id == ctx.user.id,
        )
        .with_for_update()
    )
    if action is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Action introuvable.")
    if action.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette action a déjà été traitée.")
    return action


def _note(ctx: OrgContext, action: AgentAction, text: str) -> None:
    """Informe le modèle, au tour suivant, de la décision de l'utilisateur."""
    conversation = _conversation(ctx, action.conversation_id, lock=True)
    messages = list(conversation.messages)
    _add_user(messages, [{"type": "text", "text": NOTE + text}])
    conversation.messages = messages
    conversation.updated_at = action.decided_at = now()


@router.post("/actions/{action_id}/confirm")
def confirm_action(action_id: uuid.UUID, ctx: Runner) -> studies.RunSummary:
    action = _pending(ctx, action_id)
    run = studies.start_run(uuid.UUID(action.input["scenario_id"]), ctx)
    action.status = "confirmed"
    action.output = {**(action.output or {}), "run_id": str(run.id)}
    _note(ctx, action, f"Lancement confirmé par l'utilisateur : run {run.id} mis en file.")
    return run


@router.post("/actions/{action_id}/cancel", status_code=status.HTTP_204_NO_CONTENT)
def cancel_action(action_id: uuid.UUID, ctx: Viewer) -> None:
    action = _pending(ctx, action_id)
    action.status = "cancelled"
    _note(ctx, action, f"Lancement refusé par l'utilisateur (action {action.id}).")
