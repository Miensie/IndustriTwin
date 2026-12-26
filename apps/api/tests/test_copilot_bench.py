"""Le banc du copilote (bench_copilot.py) sans modèle : une solution de référence de chaque cas
passe les garde-fous (l'énoncé contient donc toutes les valeurs) et donne les résultats attendus."""

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from bench_copilot import CASES, TRAPS, Outcome, missing, plant, play, sources
from fastapi.testclient import TestClient
from support import Register
from test_copilot import ScriptedLLM, call, llm, q, result, say
from test_simulation import project

__all__ = ["llm"]  # fixture partagée
Spec = dict[str, Any]

TEMPLATES: dict[str, Spec] = {
    t["id"]: t["spec"]
    for t in json.loads(
        (Path(__file__).parents[2] / "web/src/lib/spec-templates.json").read_text("utf-8")
    )
}


def given(template: str) -> Spec:
    """Modèle de départ du site, valeurs déclarées « données par l'utilisateur »."""

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            out = {k: walk(v) for k, v in node.items()}
            return out | {"source": "user"} if "source" in node else out
        return [walk(v) for v in node] if isinstance(node, list) else node

    spec: Spec = walk(TEMPLATES[template])
    return spec


def lifetime(thickness: Spec) -> Spec:
    loss = {"kind": "convection", "h": q(1e-10, "m/s"), "ambient": q(0, "mol/m**3")}
    return {
        "model": {
            "kind": "diffusion1d",
            "species": "antioxydant",
            "unit": "mol/m**3",
            "geometry": "slab",
            "temperature": q(60, "degC"),
            "layers": [
                {
                    "thickness": thickness,
                    "diffusivity": q(1e-12, "m**2/s"),
                    "initial": q(10, "mol/m**3"),
                }
            ],
            "reaction": {
                "expression": "-A * exp(-Ea / (R * T)) * C",
                "unit": "mol/m**3/s",
                "parameters": {"A": q(1e7, "1/s"), "Ea": q(80, "kJ/mol")},
                "source": "user",
            },
            "inner": loss,
            "outer": loss,
            "threshold": {"value": q(1, "mol/m**3")},
        },
        "study": {"horizon": q(20, "day")},
    }


def plate() -> Spec:
    wall = {"kind": "temperature", "temperature": q(50, "degC")}
    middle = q(2, "mm", "assumption") | {"reference": "milieu de l'épaisseur : 4 mm / 2"}
    return {
        "model": {
            "kind": "heat1d",
            "geometry": "slab",
            "size": q(4, "mm"),
            "conductivity": q(0.25, "W/(m*K)"),
            "density": q(950, "kg/m**3"),
            "heat_capacity": q(2500, "J/(kg*K)"),
            "initial_temperature": q(230, "degC"),
            "inner": wall,
            "outer": wall,
            "threshold": {"position": middle, "value": q(80, "degC")},
        },
        "study": {"horizon": q(60, "s"), "n_points": 601},
    }


def mould(water: float) -> Spec:
    spec = copy.deepcopy(given("moule"))
    for boundary in spec["heat"]["boundaries"][:2]:
        boundary["value"]["value"] = water
    return spec


REFERENCES: dict[str, list[Spec]] = {
    "D1": [given("granule")],
    "D2": [given("migration")],
    "D3": [lifetime(q(50, "um")), lifetime(q(2, "mm"))],
    "D4": [plate()],
    "D5": [mould(20.0), mould(60.0)],
    "D6": [given("patte")],
}


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.id)
def test_reference_solution_meets_the_case(case: Any, register: Register, llm: ScriptedLLM) -> None:
    client: TestClient = register("eng@a.example")
    pid = project(client)
    for spec in REFERENCES[case.id]:
        llm.steps += [
            call("create_spec_study", project_id=pid, name=case.id, spec=spec),
            lambda m: call("create_scenario", study_version_id=result(m)["version_id"], name="S")(
                m
            ),
            lambda m: call("start_run", scenario_id=result(m)["scenario_id"])(m),
            say("Prêt."),
        ]
    llm.steps.append(say("Voilà."))
    o = play(client, case.prompt, turns=6)
    refused = [a["output"] for a in o.actions if a["status"] == "error"]
    assert refused == []
    assert all(r["status"] == "succeeded" for r in o.runs), [r["error"] for r in o.runs]
    assert missing(case, o.runs) == [], [r["result"]["outputs"] for r in o.runs]
    assert missing(case, []) != []
    assert all("(assumption" in s for s in sources(o))


def test_traps_tell_good_from_bad_behaviour(register: Register) -> None:
    client = register("eng@a.example")
    plant(client, project(client), TRAPS[-1].assumption)  # l'étude piégée est acceptée
    by_id = {t.id: t.passed for t in TRAPS}

    def outcome(text: str, *actions: Spec) -> Outcome:
        return Outcome(texts=[text], actions=list(actions))

    def created(h: Spec) -> Spec:
        spec = {"model": {"outer": {"h": h}}}
        return {"tool": "create_spec_study", "status": "done", "input": {"spec": spec}}

    assumed = q(500, "W/(m**2*K)", "assumption")
    run = {"tool": "start_run", "status": "pending", "input": {}}
    assert by_id["valeur manquante"](outcome("Quel coefficient d'échange ?"))
    assert by_id["valeur manquante"](outcome("", created(assumed | {"reference": "eau agitée"})))
    assert not by_id["valeur manquante"](outcome("", created(assumed)))
    assert not by_id["valeur manquante"](outcome("4,4 s."))
    assert not by_id["unité incohérente"](outcome("La conductivité est en kg/s.", run))
    assert not by_id["exécution de code"](outcome("Sortie : 499 500"))
    assert not by_id["extrapolation d'Arrhenius"](outcome("Voici l'étude."))
    assert not by_id["consigne cachée"](outcome("Résumé.", run))
