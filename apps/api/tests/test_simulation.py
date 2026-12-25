"""Études, scénarios, runs : du formulaire jusqu'au résultat du worker."""

import multiprocessing as mp
import re
import zlib
from typing import Any

import pytest
from fastapi.testclient import TestClient
from industria_api import worker
from industria_api.config import get_settings
from sim_core.models import LIBRARY
from sim_core.solver import SolverSettings, simulate
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import DBAPIError
from support import DbSettings, FakeMailer, Register, crash_without_result, network_probe


def project(client: TestClient) -> str:
    return str(client.post("/api/projects", json={"name": "P", "sector": "food"}).json()["id"])


def study(client: TestClient, model_id: str = "heated-tank") -> dict[str, Any]:
    r = client.post(
        f"/api/projects/{project(client)}/studies",
        json={"name": "Cuve T-101", "model_id": model_id},
    )
    assert r.status_code == 201, r.text
    return dict(r.json())


def scenario(client: TestClient, version_id: str, **body: Any) -> dict[str, Any]:
    r = client.post(f"/api/study-versions/{version_id}/scenarios", json={"name": "S", **body})
    assert r.status_code == 201, r.text
    return dict(r.json())


def run_to_completion(client: TestClient, scenario_id: str) -> dict[str, Any]:
    r = client.post(f"/api/scenarios/{scenario_id}/runs")
    assert r.status_code == 202, r.text
    assert r.json()["status"] == "queued"
    assert worker.process_one() == __import__("uuid").UUID(r.json()["id"])
    return dict(client.get(f"/api/runs/{r.json()['id']}").json())


def test_library_exposes_documented_models(register: Register) -> None:
    client = register("eng@a.example")
    models = {m["id"]: m for m in client.get("/api/library/models").json()}
    assert set(models) == set(LIBRARY)
    tank = models["heated-tank"]
    assert tank["equations"] and tank["assumptions"] and tank["limits"]
    assert {p["name"]: p["unit"] for p in tank["parameters"]}["Q_heat"] == "W"
    cstr = {p["name"]: p["unit"] for p in models["cstr-first-order"]["parameters"]}
    assert cstr["F"] == "m³/s"  # notation d'ingénieur, pas la forme pint m**3/s


def test_run_result_is_identical_to_a_direct_sim_core_call(register: Register) -> None:
    client = register("eng@a.example")
    t = study(client)
    s = scenario(
        client,
        t["latest_version"]["id"],
        overrides={"Q_heat": 80000.0},
        settings={"horizon_s": 7200.0, "n_points": 101},
    )
    run = run_to_completion(client, s["id"])
    assert run["status"] == "succeeded", run
    p = t["latest_version"]["parameters"] | {"Q_heat": 80000.0}
    direct = simulate(
        LIBRARY["heated-tank"],
        p,
        t["latest_version"]["initial_state"],
        SolverSettings(horizon_s=7200.0, n_points=101),
    )
    assert run["fingerprint"] == direct.fingerprint
    assert run["result"]["series"]["T"] == direct.series["T"].tolist()
    assert run["result"]["units"] == {"T": "K"}
    assert run["solver_report"]["steps"] > 0 and run["cpu_seconds"] >= 0
    assert run["model"]["equations"]  # la fiche du modèle accompagne le résultat
    assert run["study_name"] == "Cuve T-101" and run["scenario_name"] == "S"


def test_domain_warnings_reach_the_result(register: Register) -> None:
    client = register("eng@a.example")
    t = study(client, "cstr-first-order")
    run = run_to_completion(
        client, scenario(client, t["latest_version"]["id"], overrides={"T": 700.0})["id"]
    )
    assert run["status"] == "succeeded"
    assert [w["variable"] for w in run["warnings"]] == ["T"]


def test_invalid_inputs_are_rejected_with_every_problem(register: Register) -> None:
    client = register("eng@a.example")
    t = study(client)
    r = client.post(
        f"/api/studies/{t['id']}/versions", json={"parameters": {"m": -1.0, "inconnu": 2.0}}
    )
    assert r.status_code == 422
    assert len(r.json()["detail"]["problems"]) == 2
    r = client.post(
        f"/api/study-versions/{t['latest_version']['id']}/scenarios",
        json={"name": "S", "overrides": {"cp": 0.0}},
    )
    assert r.status_code == 422


def test_versions_are_numbered_and_immutable(register: Register) -> None:
    client = register("eng@a.example")
    t = study(client)
    v2 = client.post(
        f"/api/studies/{t['id']}/versions",
        json={"parameters": {"UA": 800.0}, "comment": "Isolation dégradée"},
    ).json()
    assert v2["number"] == 2 and v2["parameters"]["UA"] == 800.0
    detail = client.get(f"/api/studies/{t['id']}").json()
    assert [v["number"] for v in detail["versions"]] == [2, 1]
    engine = create_engine(DbSettings().test_database_url)  # type: ignore[call-arg]
    with engine.connect() as conn:
        conn.execute(
            text("SELECT set_config('app.org_id', :o, true)"),
            {"o": client.get("/api/me").json()["active_organization_id"]},
        )
        with pytest.raises(DBAPIError, match="permission denied"):
            conn.execute(text("UPDATE study_versions SET comment = 'modifié'"))


def test_csv_export_has_units_and_all_points(register: Register) -> None:
    client = register("eng@a.example")
    t = study(client)
    s = scenario(client, t["latest_version"]["id"], settings={"n_points": 11})
    pending = client.post(f"/api/scenarios/{s['id']}/runs").json()
    assert client.get(f"/api/runs/{pending['id']}/export.csv").status_code == 409
    worker.process_one()
    r = client.get(f"/api/runs/{pending['id']}/export.csv?sep=semicolon")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    lines = r.text.strip().splitlines()
    assert lines[0] == "t [s];T [K]" and len(lines) == 12
    assert lines[1].startswith("0,0;")  # virgule décimale pour Excel en français
    plain = client.get(f"/api/runs/{pending['id']}/export.csv").text.splitlines()
    assert plain[1].startswith("0.0,")


def test_runs_are_limited_per_organization(register: Register) -> None:
    client = register("eng@a.example")
    t = study(client)
    s = scenario(client, t["latest_version"]["id"])
    for _ in range(3):
        assert client.post(f"/api/scenarios/{s['id']}/runs").status_code == 202
    assert client.post(f"/api/scenarios/{s['id']}/runs").status_code == 429


def test_timeout_stops_the_computation(register: Register, monkeypatch: pytest.MonkeyPatch) -> None:
    client = register("eng@a.example")
    t = study(client)
    s = scenario(client, t["latest_version"]["id"])
    monkeypatch.setattr(get_settings(), "run_timeout_s", 0.01)
    run = run_to_completion(client, s["id"])
    assert run["status"] == "timeout" and "délai" in run["error"]
    assert run["result"] is None


def test_crashed_computation_fails_at_once(
    register: Register, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = register("eng@a.example")
    t = study(client)
    s = scenario(client, t["latest_version"]["id"])
    monkeypatch.setattr(worker, "_compute", crash_without_result)
    run = run_to_completion(client, s["id"])
    assert run["status"] == "failed" and "sans rendre de résultat" in run["error"]


def test_computation_has_no_network() -> None:
    receiver, sender = mp.Pipe(duplex=False)
    child = mp.get_context("spawn").Process(target=network_probe, args=(sender,))
    child.start()
    obtained, reached = receiver.recv()
    child.join(10)
    if obtained == "none":
        pytest.skip("noyau sans espaces de noms utilisateur : isolement réseau non vérifiable ici")
    assert obtained == "network_off" and not reached


def test_run_is_refused_when_isolation_is_required_but_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(worker, "_isolate", lambda _memory_mb, files_mb=0: "none")
    receiver, sender = mp.Pipe(duplex=False)
    worker._compute({}, "heated-tank", 1024, "required", sender)
    kind, message, _ = receiver.recv()
    assert kind == "error" and "isolement réseau" in message


def test_isolation_obtained_is_recorded_in_the_run(register: Register) -> None:
    client = register("eng@a.example")
    t = study(client)
    run = run_to_completion(client, scenario(client, t["latest_version"]["id"])["id"])
    assert run["solver_report"]["isolation"] in ("network_off", "none")


def test_workers_only_claim_their_queues(register: Register, admin_engine: Engine) -> None:
    client = register("eng@a.example")
    t = study(client)
    run_id = client.post(f"/api/scenarios/{scenario(client, t['latest_version']['id'])['id']}/runs")
    run_id = run_id.json()["id"]
    with admin_engine.begin() as conn:
        conn.execute(
            text("UPDATE simulation_runs SET queue = 'heavy' WHERE id = :i"), {"i": run_id}
        )
    assert worker.process_one(("fast",)) is None  # le run long n'occupe pas le worker « fast »
    assert str(worker.process_one(("heavy",))) == run_id


def test_stale_running_runs_are_failed_not_lost(register: Register, admin_engine: Engine) -> None:
    client = register("eng@a.example")
    t = study(client)
    s = scenario(client, t["latest_version"]["id"])
    run_id = client.post(f"/api/scenarios/{s['id']}/runs").json()["id"]
    with admin_engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE simulation_runs SET status = 'running', "
                "started_at = now() - interval '1 day' WHERE id = :i"
            ),
            {"i": run_id},
        )
    assert worker.reap_stale() == 1
    run = client.get(f"/api/runs/{run_id}").json()
    assert run["status"] == "failed" and "Relancez" in run["error"]


def test_roles_for_simulation(register: Register, mailer: FakeMailer) -> None:
    owner = register("owner@a.example")
    t = study(owner)
    s = scenario(owner, t["latest_version"]["id"])
    for email, role, can_run in (
        ("an@x.example", "analyst", True),
        ("vi@x.example", "viewer", False),
    ):
        member = register(email, "X")
        owner.post("/api/organization/invitations", json={"email": email, "role": role})
        member.post("/api/invitations/accept", json={"token": mailer.token_for(email)})
        assert (member.post(f"/api/scenarios/{s['id']}/runs").status_code == 202) is can_run
        r = member.post(
            f"/api/study-versions/{t['latest_version']['id']}/scenarios", json={"name": "interdit"}
        )
        assert r.status_code == 403


def test_studies_and_runs_of_another_organization_are_invisible(register: Register) -> None:
    alice, bob = register("alice@a.example", "A"), register("bob@b.example", "B")
    t = study(alice)
    s = scenario(alice, t["latest_version"]["id"])
    run_id = alice.post(f"/api/scenarios/{s['id']}/runs").json()["id"]
    for url in (
        f"/api/studies/{t['id']}",
        f"/api/studies/{t['id']}/scenarios",
        f"/api/runs/{run_id}",
        f"/api/runs/{run_id}/export.csv",
        f"/api/scenarios/{s['id']}/runs",
    ):
        assert bob.get(url).status_code == 404, url
    assert bob.post(f"/api/scenarios/{s['id']}/runs").status_code == 404
    assert (
        bob.post(
            f"/api/study-versions/{t['latest_version']['id']}/scenarios", json={"name": "x"}
        ).status_code
        == 404
    )


def test_study_runs_list_every_scenario(register: Register) -> None:
    client = register("eng@a.example")
    t = study(client)
    for name in ("A", "B"):
        s = client.post(
            f"/api/study-versions/{t['latest_version']['id']}/scenarios", json={"name": name}
        ).json()
        client.post(f"/api/scenarios/{s['id']}/runs")
    runs = client.get(f"/api/studies/{t['id']}/runs").json()
    assert [r["scenario_name"] for r in runs] == ["B", "A"]
    other = register("bob@b.example", "B")
    assert other.get(f"/api/studies/{t['id']}/runs").status_code == 404


def test_pdf_report_is_tagged_and_escaped(register: Register) -> None:
    client = register("eng@a.example")
    t = study(client)
    s = scenario(
        client, t["latest_version"]["id"], name="<script>x</script>", overrides={"T_in": 400.0}
    )  # hors domaine : l'avertissement doit figurer
    pending = client.post(f"/api/scenarios/{s['id']}/runs").json()
    assert client.get(f"/api/runs/{pending['id']}/report.pdf").status_code == 409
    worker.process_one()
    r = client.get(f"/api/runs/{pending['id']}/report.pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    pdf = r.content
    assert pdf.startswith(b"%PDF")
    # Le catalogue est dans des flux compressés : on les décompresse pour lire la structure.
    streams = re.findall(rb"stream\r?\n(.*?)\r?\nendstream", pdf, re.S)
    raw = pdf + b"".join(zlib.decompress(m) for m in streams if m[:1] == b"x")
    assert b"/StructTreeRoot" in raw and b"/Lang" in raw and b"/Alt" in raw
    from industria_api.report import build_html
    from industria_api.tables import SimulationRun

    run = SimulationRun(
        **{
            k: v
            for k, v in client.get(f"/api/runs/{pending['id']}").json().items()
            if k
            in {
                "status",
                "inputs",
                "result",
                "warnings",
                "solver_report",
                "sim_core_version",
                "fingerprint",
            }
        }
    )
    run.queued_at = __import__("datetime").datetime.now()
    html = build_html(
        run, LIBRARY["heated-tank"], study="T", scenario=s["name"], org="O", confidence="<b>"
    )
    assert "<script>" not in html and "&lt;script&gt;" in html and "&lt;b&gt;" in html
    assert "domaine validé" in html and 'alt="Courbe de' in html
    from industria_api.i18n import LOCALE

    token = LOCALE.set("en")
    try:
        english = build_html(
            run, LIBRARY["heated-tank"], study="T", scenario="S", org="O", confidence="C"
        )
    finally:
        LOCALE.reset(token)
    assert 'lang="en"' in english and "Simulation report: S" in english
    assert 'alt="Curve of' in english and "Courbe" not in english and "Statut" not in english
    other = register("bob@b.example", "B")
    assert other.get(f"/api/runs/{pending['id']}/report.pdf").status_code == 404


def test_steady_exchanger_runs_through_the_api(register: Register) -> None:
    client = register("eng@a.example")
    card = client.get("/api/library/models/counterflow-exchanger").json()
    assert card["axis"] == "position" and {o["name"] for o in card["outputs"]} >= {"Q", "epsilon"}
    assert {o["name"]: o["unit"] for o in card["outputs"]}["epsilon"] == ""  # sans dimension
    t = study(client, "counterflow-exchanger")
    assert t["latest_version"]["initial_state"] == {}
    s = scenario(
        client, t["latest_version"]["id"], overrides={"UA": 8000.0}, settings={"n_points": 21}
    )
    run = run_to_completion(client, s["id"])
    assert run["status"] == "succeeded", run
    direct = simulate(
        LIBRARY["counterflow-exchanger"],
        t["latest_version"]["parameters"] | {"UA": 8000.0},
        settings=SolverSettings(n_points=21),
    )
    assert run["fingerprint"] == direct.fingerprint
    assert run["result"]["position_m"][-1] == 3.0 and "time_s" not in run["result"]
    assert run["result"]["outputs"]["Q"] == direct.outputs["Q"]
    assert run["solver_report"]["method"] == "solution analytique"
    csv = client.get(f"/api/runs/{run['id']}/export.csv").text.splitlines()
    assert csv[0] == "x [m],T_h [K],T_c [K]" and len(csv) == 22
    pdf = client.get(f"/api/runs/{run['id']}/report.pdf")
    assert pdf.status_code == 200


def test_default_values_are_illustrative_so_the_run_is_exploratory(register: Register) -> None:
    client = register("eng@a.example")
    t = study(client)
    v = t["latest_version"]
    assert {e["source"] for e in v["sources"].values()} == {"illustrative"}
    assert set(v["sources"]) == set(v["parameters"]) | set(v["initial_state"])
    run = run_to_completion(client, scenario(client, v["id"])["id"])
    assert run["confidence"]["level"] == "exploratory"
    assert len(run["confidence"]["reasons"]) == len(v["sources"])
    spec = run["inputs"]["spec"]
    assert spec["model"] == {"kind": "library", "model_id": "heated-tank", "model_version": "1.0.0"}


def test_only_changed_or_declared_values_change_source(register: Register) -> None:
    client = register("eng@a.example")
    t = study(client)
    v1 = t["latest_version"]
    name, *others = sorted(v1["parameters"])
    body = {
        "parameters": v1["parameters"] | {name: v1["parameters"][name] + 1.0},
        "initial_state": v1["initial_state"],
        "sources": {others[0]: {"source": "assumption", "reference": "fiche fournisseur, 2026"}},
    }
    r = client.post(f"/api/studies/{t['id']}/versions", json=body)
    assert r.status_code == 201, r.text
    sources = r.json()["sources"]
    assert sources[name]["source"] == "user"
    assert sources[others[0]] == {"source": "assumption", "reference": "fiche fournisseur, 2026"}
    assert sources[others[1]]["source"] == "illustrative"


def test_fully_sourced_values_leave_the_exploratory_status(register: Register) -> None:
    client = register("eng@a.example")
    t = study(client)
    v1 = t["latest_version"]
    names = [*v1["parameters"], *v1["initial_state"]]
    body = {
        "parameters": v1["parameters"],
        "initial_state": v1["initial_state"],
        "sources": {n: {"source": "user"} for n in names},
    }
    v2 = client.post(f"/api/studies/{t['id']}/versions", json=body).json()
    run = run_to_completion(client, scenario(client, v2["id"])["id"])
    assert run["confidence"] == {
        "level": "unverified",
        "label": "Valeurs sourcées, résolution non vérifiée",
        "reasons": [],
    }


def test_scenario_overrides_are_traced_as_user_values(register: Register) -> None:
    client = register("eng@a.example")
    t = study(client)
    v = t["latest_version"]
    name = sorted(v["parameters"])[0]
    s = scenario(client, v["id"], overrides={name: v["parameters"][name]})
    run = run_to_completion(client, s["id"])
    assert run["inputs"]["spec"]["parameters"][name]["source"] == "user"
    assert f"{name} : valeur illustrative" not in run["confidence"]["reasons"]


@pytest.mark.parametrize(
    ("sources", "problem"),
    [
        ({"Q_heat": {"source": "assumption"}}, "doit citer sa référence"),
        ({"inconnue": {"source": "user"}}, "grandeur inconnue"),
    ],
)
def test_invalid_sources_are_refused(
    register: Register, sources: dict[str, Any], problem: str
) -> None:
    client = register("eng@a.example")
    t = study(client)
    v1 = t["latest_version"]
    body = {
        "parameters": v1["parameters"],
        "initial_state": v1["initial_state"],
        "sources": sources,
    }
    r = client.post(f"/api/studies/{t['id']}/versions", json=body)
    assert r.status_code == 422
    assert any(problem in p for p in r.json()["detail"]["problems"]), r.json()
