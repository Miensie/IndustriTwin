"""Copilote (tranche 1.10a) : outils, garde-fous et confirmation, avec un modèle scripté."""

import io
import json
import urllib.error
from collections.abc import Callable, Iterator
from email.message import Message
from typing import Any

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from industria_api import copilot, worker
from industria_api.config import get_settings
from industria_api.main import app
from support import FakeMailer, Register
from test_rbac import join
from test_simulation import project

Step = Callable[[list[dict[str, Any]]], list[dict[str, Any]]]


class ScriptedLLM:
    """Rejoue des réponses ; chaque étape lit la conversation (résultats d'outils compris)."""

    def __init__(self) -> None:
        self.steps: list[Step] = []
        self.tools: list[list[str]] = []

    def __call__(
        self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> dict[str, Any]:
        assert "{language}" not in system
        self.tools.append([t["name"] for t in tools])
        content = self.steps.pop(0)(messages)
        stop = "tool_use" if any(b["type"] == "tool_use" for b in content) else "end_turn"
        return {"content": content, "stop_reason": stop, "usage": {"input_tokens": 10}}


@pytest.fixture
def llm() -> Iterator[ScriptedLLM]:
    fake = ScriptedLLM()
    app.dependency_overrides[copilot.get_llm] = lambda: fake
    yield fake
    app.dependency_overrides.pop(copilot.get_llm)


def call(tool: str, **args: Any) -> Step:
    return lambda _: [{"type": "tool_use", "id": f"toolu_{tool}", "name": tool, "input": args}]


def say(text: str) -> Step:
    return lambda _: [{"type": "text", "text": text}]


def result(messages: list[dict[str, Any]]) -> Any:
    """Contenu du dernier résultat d'outil de la conversation."""
    block = messages[-1]["content"][-1]
    assert block["type"] == "tool_result", block
    return json.loads(block["content"])


def q(value: float, unit: str, source: str = "user") -> dict[str, Any]:
    return {"value": value, "unit": unit, "source": source}


DECAY = {
    "model": {
        "kind": "kinetics",
        "unit": "mol/m**3",
        "temperature": q(25, "degC"),
        "species": {"A": q(1, "mol/m**3")},
        "reactions": [
            {
                "equation": "A ->",
                "rate": {
                    "expression": "k * A",
                    "unit": "mol/m**3/s",
                    "parameters": {"k": q(0.01, "1/s")},
                    "source": "user",
                },
            }
        ],
    },
    "study": {"horizon": q(100, "s"), "n_points": 11},
}
ASK = "Décroissance A -> à 25 °C, k = 0,01 1/s, A initial 1 mol/m3, sur 100 s."


def conversation(client: TestClient) -> str:
    r = client.post("/api/copilot/conversations")
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def send(client: TestClient, conv: str, text: str) -> dict[str, Any]:
    r = client.post(f"/api/copilot/conversations/{conv}/messages", json={"text": text})
    assert r.status_code == 200, r.text
    return dict(r.json())


def test_copilot_needs_a_key(register: Register, monkeypatch: pytest.MonkeyPatch) -> None:
    no_key = get_settings().model_copy(update={"gemini_api_key": None, "anthropic_api_key": None})
    monkeypatch.setattr(
        "industria_api.copilot.get_settings", lambda: no_key
    )  # même si .env a une clé
    client = register("eng@a.example")
    r = client.post(
        f"/api/copilot/conversations/{conversation(client)}/messages", json={"text": "Bonjour"}
    )
    assert r.status_code == 503


def test_builds_and_runs_a_study_only_after_confirmation(
    register: Register, llm: ScriptedLLM
) -> None:
    client = register("eng@a.example")
    pid = project(client)
    conv = conversation(client)
    llm.steps = [
        call("create_spec_study", project_id=pid, name="Décroissance", spec=DECAY),
        lambda m: call("create_scenario", study_version_id=result(m)["version_id"], name="S")(m),
        lambda m: call("start_run", scenario_id=result(m)["scenario_id"])(m),
        say("Le scénario est prêt : confirmez le lancement."),
    ]
    reply = send(client, conv, ASK)
    assert [a["tool"] for a in reply["actions"]] == [
        "create_spec_study",
        "create_scenario",
        "start_run",
    ]
    assert [a["status"] for a in reply["actions"]] == ["done", "done", "pending"]
    assert "create_spec_study" in llm.tools[0]
    study_id = reply["actions"][0]["output"]["study_id"]
    assert client.get(f"/api/studies/{study_id}/runs").json() == []  # rien sans confirmation

    pending = reply["actions"][2]["id"]
    run = client.post(f"/api/copilot/actions/{pending}/confirm")
    assert run.status_code == 200, run.text
    assert client.post(f"/api/copilot/actions/{pending}/confirm").status_code == 409
    worker.process_one()

    def answer(m: list[dict[str, Any]]) -> list[dict[str, Any]]:
        last = result(m)["series"]["A"]["last"]
        return say(f"Après 100 s, A vaut {last:.3g} mol/m³.")(m)

    llm.steps = [call("get_run", run_id=run.json()["id"]), answer]
    reply = send(client, conv, "Que vaut A à la fin ?")
    assert reply["unsourced"] == [] and "0.368" in reply["text"]
    llm.steps = [say("A vaut 0,42 mol/m³.")]  # nombre inventé
    assert send(client, conv, "Et sinon ?")["unsourced"] == ["0,42"]

    detail = client.get(f"/api/copilot/conversations/{conv}").json()
    assert detail["title"].startswith("Décroissance")
    assert [m["role"] for m in detail["messages"]].count("user") == 3  # notes masquées
    assert not any("[Matprocess]" in m["text"] for m in detail["messages"])
    assert [a["tool"] for m in detail["messages"] for a in m["actions"]] == [
        "create_spec_study",
        "create_scenario",
        "start_run",
        "get_run",
    ]
    assert [m["unsourced"] for m in detail["messages"]][-1] == ["0,42"]


def test_values_must_come_from_the_user(register: Register, llm: ScriptedLLM) -> None:
    client = register("eng@a.example")
    pid = project(client)
    conv = conversation(client)
    invented = json.loads(json.dumps(DECAY))
    invented["model"]["reactions"][0]["rate"]["parameters"]["k"] = q(0.02, "1/s")
    invented["model"]["assumptions"] = [{"text": "mélange parfait", "status": "validated"}]
    llm.steps = [
        call("create_spec_study", project_id=pid, name="X", spec=invented),
        say("Il me manque la constante k."),
    ]
    action = send(client, conv, ASK)["actions"][0]
    assert action["status"] == "error"
    problems = action["output"]["error"]["problems"]
    assert any("model.reactions.0.rate.parameters.k" in p for p in problems)
    assert any("seul l'ingénieur" in p for p in problems)
    assert client.get(f"/api/projects/{pid}/studies").json() == []


def test_tools_follow_the_role(register: Register, mailer: FakeMailer, llm: ScriptedLLM) -> None:
    owner, viewer = register("owner@a.example", "A"), register("viewer@x.example", "X")
    join(owner, viewer, "viewer@x.example", "viewer", mailer)
    pid = project(owner)
    conv = conversation(viewer)
    llm.steps = [
        call("create_spec_study", project_id=pid, name="X", spec=DECAY),
        say("Je ne peux pas créer d'étude avec votre rôle."),
    ]
    action = send(viewer, conv, ASK)["actions"][0]
    assert action["status"] == "error" and "create_spec_study" not in llm.tools[0]
    assert "start_run" not in llm.tools[0] and "get_run" in llm.tools[0]
    assert owner.get(f"/api/copilot/conversations/{conv}").status_code == 404  # privée


def test_numbers_check() -> None:
    assert copilot.unsourced("T = 4,42 s puis 37.5 s ; 3 étapes", [4.4161, 37.5]) == []
    assert copilot.unsourced("cœur à 61 °C", [60.0]) == ["61"]
    run = "run 0194a3b2-1c2d-7e3f-8a9b-0123456789ab"
    assert copilot.unsourced(f"{run} : 1e-2 1/s", [0.01]) == []
    assert copilot.unsourced("run 0194a3b2, 1 200 W, 1,2 × 10⁻⁴ m²/s", [1200, 1.2e-4]) == []
    assert copilot.source_problems(DECAY, copilot.stated(ASK), None) == []


@pytest.mark.parametrize(
    ("text", "value", "unit", "ok"),
    [
        ("épaisseur 5 mm", 5, "mm", True),
        ("épaisseur 5mm", 0.005, "m", True),  # conversion exacte
        ("épaisseur 5 mm", 5, "m", False),  # bon nombre, mauvaise unité
        ("à 25 °C", 298.15, "K", True),
        ("à 25 °C", 25, "K", False),
        ("D = 1,2×10⁻⁴ m²/s", 1.2e-4, "m**2/s", True),
        ("h = 1 500 W/(m²·K)", 1500, "W/m**2/K", True),
        ("pendant 2 heures", 7200, "s", True),
        ("une épaisseur de 5", 5, "mm", True),  # sans unité : la valeur suffit
        ("épaisseur 5 mm", 6, "mm", False),
    ],
)
def test_user_values_are_compared_with_their_unit(
    text: str, value: float, unit: str, ok: bool
) -> None:
    assert (copilot.source_problems({"x": q(value, unit)}, copilot.stated(text), None) == []) is ok


def test_the_origin_is_not_an_invented_value() -> None:
    spec = {"threshold": {"position": q(0, "m"), "value": q(0, "degC")}}
    assert len(copilot.source_problems(spec, [], None)) == 1  # 0 °C, lui, doit être donné


def test_gemini_gateway_translates_tools_and_returns_signatures(
    register: Register, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Conversation complète par la passerelle Gemini, réponses HTTP enregistrées à la main."""
    settings = get_settings().model_copy(
        update={"copilot_model": "gemini-3.8-flash", "gemini_api_key": "clé"}
    )
    monkeypatch.setattr("industria_api.copilot.get_settings", lambda: settings)
    sent: list[dict[str, Any]] = []
    calls = [
        {
            "functionCall": {"id": "a", "name": "list_projects", "args": {}},
            "thoughtSignature": "S1",
        },
        {"functionCall": {"id": "b", "name": "get_run", "args": {}}},  # appel parallèle, invalide
    ]
    replies = [
        [{"text": "je réfléchis", "thought": True}, *calls],
        [{"text": "Un projet."}],
        [{"text": "Rien de plus."}],
    ]

    def post(url: str, headers: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
        assert url.endswith("/gemini-3.8-flash:generateContent") and "clé" not in url
        assert headers == {"x-goog-api-key": "clé"}
        sent.append(body)
        usage = {
            "promptTokenCount": 100,
            "cachedContentTokenCount": 40,
            "candidatesTokenCount": 5,
            "thoughtsTokenCount": 7,
        }
        parts = replies[len(sent) - 1]
        return {"candidates": [{"content": {"parts": parts}}], "usageMetadata": usage}

    monkeypatch.setattr("industria_api.copilot._post", post)
    client = register("eng@a.example")
    project(client)
    conv = conversation(client)
    reply = send(client, conv, "Quels projets ?")
    assert reply["text"] == "Un projet."
    assert [(a["tool"], a["status"]) for a in reply["actions"]] == [
        ("list_projects", "done"),
        ("get_run", "error"),
    ]
    send(client, conv, "Et après ?")

    names = [t["name"] for t in sent[0]["tools"][0]["functionDeclarations"]]
    assert "create_spec_study" in names
    assert [c["role"] for c in sent[2]["contents"]] == ["user", "model", "user", "model", "user"]
    assert (
        sent[1]["contents"][1]["parts"] == calls
    )  # signature rendue telle quelle, relue de la base
    ok, refused = (p["functionResponse"] for p in sent[1]["contents"][2]["parts"])
    assert (ok["id"], ok["name"], list(ok["response"])) == ("a", "list_projects", ["result"])
    assert (refused["id"], refused["name"], list(refused["response"])) == (
        "b",
        "get_run",
        ["error"],
    )

    # Reprise de la même conversation avec Anthropic : pas de signature de Gemini.
    monkeypatch.setattr("industria_api.copilot._post", lambda *a: a[2])
    message = {"type": "tool_use", "id": "a", "name": "x", "input": {}, copilot.SIGNATURE: "S1"}
    history = [{"role": "assistant", "content": [message]}]
    body = copilot.anthropic_llm("", history, [])
    assert copilot.SIGNATURE not in body["messages"][0]["content"][0]
    assert "cache_control" not in message  # l'historique enregistré n'est pas modifié


@pytest.mark.parametrize(
    ("error", "waits", "code"),
    [
        ('{"retryDelay": "12s", "quotaId": "RequestsPerMinute"}', [13.0], 200),
        ('{"retryDelay": "12s", "quotaId": "GenerateRequestsPerDayPerProject"}', [], 429),
        ('{"retryDelay": "3600s"}', [], 429),
    ],
)
def test_gateway_waits_for_the_minute_quota_only(
    error: str, waits: list[float], code: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    answers: list[Any] = [
        urllib.error.HTTPError("", 429, "", Message(), io.BytesIO(error.encode())),
        io.BytesIO(b'{"ok": true}'),
    ]

    def urlopen(*_: Any, **__: Any) -> Any:
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    slept: list[float] = []
    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    monkeypatch.setattr("time.sleep", slept.append)
    if code == 200:
        assert copilot._post("https://x.example", {}, {}) == {"ok": True}
    else:
        with pytest.raises(HTTPException) as raised:
            copilot._post("https://x.example", {}, {})
        assert raised.value.status_code == code
    assert slept == waits


def test_an_empty_model_reply_does_not_block_the_conversation(
    register: Register, llm: ScriptedLLM
) -> None:
    client = register("eng@a.example")
    conv = conversation(client)
    llm.steps = [lambda _: [], say("Bonjour.")]
    assert client.get("/api/copilot/conversations").json() == []  # vide : pas listée
    assert "Reformulez" in send(client, conv, "Bonjour")["text"]
    assert send(client, conv, "Bonjour ?")["text"] == "Bonjour."
    assert [c["title"] for c in client.get("/api/copilot/conversations").json()] == ["Bonjour"]
