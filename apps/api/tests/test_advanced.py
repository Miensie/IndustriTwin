"""Études avancées : spécification complète (cinétique, 1D, éléments finis) jusqu'au résultat."""

import json
import math
import uuid
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from industria_api import worker
from support import Register
from test_simulation import project


def q(value: float, unit: str, source: str = "illustrative") -> dict[str, Any]:
    return {"value": value, "unit": unit, "source": source}


DECAY: dict[str, Any] = {
    "model": {
        "kind": "kinetics",
        "unit": "mol/m**3",
        "temperature": q(25, "degC"),
        "species": {"A": q(1.0, "mol/m**3")},
        "reactions": [
            {
                "equation": "A ->",
                "rate": {
                    "expression": "k * A",
                    "unit": "mol/m**3/s",
                    "parameters": {"k": q(1e-2, "1/s")},
                    "source": "user",
                },
            }
        ],
    },
    "study": {"horizon": q(100, "s", "user"), "n_points": 11},
}

HEAT_SQUARE: dict[str, Any] = {
    "kind": "fem",
    "geometry": {
        "dim": 2,
        "shapes": [{"kind": "rectangle", "id": "s", "x": 0, "y": 0, "width": 1, "height": 1}],
        "selections": [
            {"kind": "domains", "name": "tout", "shapes": ["s"]},
            {"kind": "boundaries", "name": "gauche", "box": [0, 0, 0, 0, 1, 0]},
            {"kind": "boundaries", "name": "droite", "box": [1, 0, 0, 1, 1, 0]},
        ],
        "mesh": {"size_max": 0.25},
    },
    "materials": [{"domains": "tout", "conductivity": q(1, "W/(m*K)")}],
    "heat": {
        "boundaries": [
            {"boundary": "gauche", "kind": "temperature", "value": q(100, "degC")},
            {"boundary": "droite", "kind": "temperature", "value": q(0, "degC")},
        ]
    },
}


def spec_study(client: TestClient, spec: dict[str, Any]) -> dict[str, Any]:
    r = client.post(
        f"/api/projects/{project(client)}/spec-studies", json={"name": "A", "spec": spec}
    )
    assert r.status_code == 201, r.text
    return dict(r.json())


def run(
    client: TestClient,
    version_id: str,
    overrides: dict[str, float],
    queues: tuple[str, ...] = ("fast",),
) -> dict[str, Any]:
    s = client.post(
        f"/api/study-versions/{version_id}/scenarios", json={"name": "S", "overrides": overrides}
    )
    assert s.status_code == 201, s.text
    r = client.post(f"/api/scenarios/{s.json()['id']}/runs")
    assert r.status_code == 202, r.text
    assert worker.process_one(queues) == uuid.UUID(r.json()["id"])
    return dict(client.get(f"/api/runs/{r.json()['id']}").json())


def test_kinetics_study_runs_with_scenario_values(register: Register) -> None:
    client = register("eng@a.example")
    study = spec_study(client, DECAY)
    assert study["model_id"] == "spec:kinetics"
    version = study["latest_version"]
    assert version["spec"]["model"]["kind"] == "kinetics"
    result = run(client, version["id"], {"model.reactions.0.rate.parameters.k": 2e-2})
    assert result["status"] == "succeeded", result["error"]
    a = result["result"]["series"]["A"]
    assert a[-1] == pytest_approx(math.exp(-2e-2 * 100))
    # Valeur du scénario : saisie par l'utilisateur ; l'espèce reste illustrative.
    assert result["confidence"]["level"] == "exploratory"
    assert "model.species.A : valeur illustrative" in result["confidence"]["reasons"]
    assert not any("parameters.k" in r for r in result["confidence"]["reasons"])
    detail = client.get(f"/api/studies/{study['id']}").json()
    assert detail["model"] is None and detail["versions"][0]["spec"] is not None
    csv = client.get(f"/api/runs/{result['id']}/export.csv").text
    assert csv.startswith("t [s],A [mol/m**3]")
    assert client.get(f"/api/runs/{result['id']}/report.pdf").status_code == 409


def pytest_approx(x: float) -> Any:
    return pytest.approx(x, rel=1e-5)


def test_fem_study_runs_on_the_heavy_queue(register: Register) -> None:
    client = register("eng@a.example")
    study = spec_study(client, HEAT_SQUARE)
    version_id = study["latest_version"]["id"]
    s = client.post(f"/api/study-versions/{version_id}/scenarios", json={"name": "S"}).json()
    run_id = client.post(f"/api/scenarios/{s['id']}/runs").json()["id"]
    assert worker.process_one(("fast",)) is None  # les éléments finis ne bloquent pas « fast »
    assert str(worker.process_one(("heavy",))) == run_id
    result = client.get(f"/api/runs/{run_id}").json()
    assert result["status"] == "succeeded", result["error"]
    field = result["result"]["field"]
    temperatures = field["point_data"]["T"]
    assert len(temperatures) == len(field["points"])
    assert min(temperatures) == pytest_approx(273.15) and max(temperatures) == pytest_approx(373.15)
    assert result["result"]["outputs"]["T_max"] == pytest_approx(373.15)
    assert result["solver_report"]["elements"] == len(field["cells"])


def test_invalid_specs_and_overrides_are_refused(register: Register) -> None:
    client = register("eng@a.example")
    pid = project(client)
    bad = client.post(
        f"/api/projects/{pid}/spec-studies",
        json={
            "name": "X",
            "spec": {
                **DECAY,
                "model": {
                    **DECAY["model"],
                    "reactions": [{**DECAY["model"]["reactions"][0], "equation": "A -> X"}],
                },
            },
        },
    )
    assert bad.status_code == 422 and bad.json()["detail"]["problems"]
    study = spec_study(client, DECAY)
    vid = study["latest_version"]["id"]
    r = client.post(
        f"/api/study-versions/{vid}/scenarios", json={"name": "S", "overrides": {"model.nope": 1.0}}
    )
    assert r.status_code == 422 and "model.nope" in r.json()["detail"]["problems"][0]
    # Une nouvelle version garde le type de l'étude ; les routes ne se mélangent pas.
    other = client.post(f"/api/studies/{study['id']}/spec-versions", json={"spec": HEAT_SQUARE})
    assert other.status_code == 422
    assert client.post(f"/api/studies/{study['id']}/versions", json={}).status_code == 409
    v2 = client.post(
        f"/api/studies/{study['id']}/spec-versions", json={"spec": DECAY, "comment": "même modèle"}
    )
    assert v2.status_code == 201 and v2.json()["number"] == 2


def test_failing_study_reports_a_useful_message(register: Register) -> None:
    client = register("eng@a.example")
    spec = {**HEAT_SQUARE, "heat": {"boundaries": []}}  # stationnaire sans condition imposée
    study = spec_study(client, spec)
    result = run(client, study["latest_version"]["id"], {}, ("heavy",))
    assert result["status"] == "failed" and "constante" in result["error"]


def test_web_templates_are_valid_specs(register: Register) -> None:
    """Les modèles de départ de l'éditeur (apps/web) restent acceptés par l'API."""
    templates = json.loads(
        (Path(__file__).parents[2] / "web/src/lib/spec-templates.json").read_text("utf-8")
    )
    client = register("eng@a.example")
    pid = project(client)
    for t in templates:
        r = client.post(
            f"/api/projects/{pid}/spec-studies", json={"name": t["id"], "spec": t["spec"]}
        )
        assert r.status_code == 201, (t["id"], r.text)


def test_d5_survives_storage_with_the_course_result(register: Register) -> None:
    """Spec relue depuis PostgreSQL (JSONB ne garde pas l'ordre des clés) : 31,5 s du cours."""
    templates = json.loads(
        (Path(__file__).parents[2] / "web/src/lib/spec-templates.json").read_text("utf-8")
    )
    moule = next(t for t in templates if t["id"] == "moule")
    client = register("eng@a.example")
    study = spec_study(client, moule["spec"])
    result = run(client, study["latest_version"]["id"], {}, ("heavy",))
    assert result["status"] == "succeeded", result["error"]
    assert result["result"]["outputs"]["t_threshold"] == pytest.approx(31.5, abs=0.25)
