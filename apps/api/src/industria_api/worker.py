"""Worker de simulation : python -m industria_api.worker

Réclame les runs de ses files (PostgreSQL, SKIP LOCKED) et exécute chacun dans un processus
séparé : délai dur, limite mémoire, aucun fichier écrit, réseau coupé. Aucun calcul n'a lieu dans
le processus de l'API. Plusieurs workers peuvent tourner en parallèle, sur des files différentes :
  python -m industria_api.worker --queues fast
  python -m industria_api.worker --queues heavy
"""

import argparse
import hashlib
import logging
import math
import multiprocessing as mp
import os
import time
import uuid
from multiprocessing.connection import Connection
from typing import Any

from engine_fem.fem import FemError
from engine_fem.geometry import MeshError
from engine_fem.study import FemStudy, simulate_fem
from sim_core import __version__ as sim_core_version
from sim_core.contract import RunResult
from sim_core.models import LIBRARY
from sim_core.solver import ParameterError, SolverSettings, simulate
from sim_core.spec import ModelSpec, simulate_spec
from sqlalchemy import text

from industria_api.config import get_settings
from industria_api.db import open_session, set_tenant
from industria_api.deps import now
from industria_api.tables import SimulationRun

log = logging.getLogger("industria.worker")


QUEUES = ("fast", "heavy")


def _isolate(memory_mb: int, files_mb: int = 0) -> str:
    """Bac à sable du processus de calcul. Rend l'isolement réseau obtenu : "network_off" ou
    "none" (noyau sans espaces de noms utilisateur, ou hors Linux)."""
    try:
        import resource  # Linux uniquement : la production et la CI tournent sous Linux

        limit = memory_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
        size = files_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_FSIZE, (size, size))  # aucun fichier, sauf maillage
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    except ImportError, ValueError, OSError:
        pass
    try:
        # Nouvel espace réseau vide (pas même de boucle locale active) : aucun accès possible.
        os.unshare(os.CLONE_NEWUSER | os.CLONE_NEWNET)
    except AttributeError, OSError:
        return "none"
    return "network_off"


def _finite(x: float) -> float | None:
    return x if math.isfinite(x) else None  # JSONB refuse NaN : « jamais atteint » devient null


def _library_payload(result: RunResult, obtained: str) -> dict[str, Any]:
    res: dict[str, Any] = {
        "series": {k: v.tolist() for k, v in result.series.items()},
        "units": dict(result.units),
    }
    if result.time_s.size:
        res["time_s"] = result.time_s.tolist()
    if result.position_m is not None:  # profils (stationnaire) ou champ 1D
        res["position_m"] = result.position_m.tolist()
    if result.position_m is not None or result.outputs:
        res["outputs"] = {k: _finite(v) for k, v in result.outputs.items()}
    if result.field_tx is not None:
        res["field_tx"] = result.field_tx.tolist()
    return {
        "sim_core_version": result.sim_core_version,
        "fingerprint": result.fingerprint,
        "status": result.status,
        "message": result.message,
        "solver_report": {
            "method": result.stats.method,
            "rtol": result.stats.rtol,
            "atol": result.stats.atol,
            "steps": result.stats.steps,
            "rhs_evaluations": result.stats.rhs_evaluations,
            "jacobian_evaluations": result.stats.jacobian_evaluations,
            "message": result.message,
            "isolation": obtained,
        },
        "warnings": [{"variable": w.variable, "message": w.message} for w in result.warnings],
        "result": res,
    }


MAX_FIELD_POINTS = 200_000


def _fem_payload(spec: FemStudy, obtained: str) -> dict[str, Any]:
    r = simulate_fem(spec)
    mesh, dim = r.mesh, r.mesh.dim
    res: dict[str, Any] = {
        "series": {},
        "units": {},
        "outputs": {k: _finite(v) for k, v in r.outputs.items()},
    }
    warnings = []
    point_data: dict[str, Any] = {}
    cell_data: dict[str, Any] = {}
    if r.heat is not None:
        if r.heat.time_s.size > 1:
            res["time_s"] = r.heat.time_s.tolist()
            res["series"] = {k: v.tolist() for k, v in r.heat.probes.items()}
            res["units"] = dict.fromkeys(r.heat.probes, "K")
        point_data["T"] = r.heat.at_vertices().tolist()
    if r.mechanics is not None:
        point_data["u"] = r.mechanics.displacement.tolist()
        cell_data["von_mises"] = r.mechanics.von_mises.tolist()
    # shortcut: champs en JSONB ; stockage objet quand les maillages dépasseront cette taille.
    if len(mesh.points) <= MAX_FIELD_POINTS:
        res["field"] = {
            "points": mesh.points.tolist(),
            "cells": mesh.cells[:, : dim + 1].tolist(),
            "point_data": point_data,
            "cell_data": cell_data,
            "units": {"T": "K", "u": "m", "von_mises": "Pa"},
        }
    else:
        warnings.append({"variable": "champ", "message": "Maillage trop grand : champ non stocké."})
    return {
        "sim_core_version": sim_core_version,
        "fingerprint": hashlib.sha256(
            f"{sim_core_version}|{spec.model_dump_json()}".encode()
        ).hexdigest(),
        "status": "converged",
        "message": "Calcul par éléments finis terminé.",
        "solver_report": {
            "method": f"éléments finis P{spec.element_order}",
            "elements": len(mesh.cells),
            "nodes": len(mesh.points),
            "mesh_quality_min": mesh.quality_min,
            "message": "Solveur direct creux (SciPy)",
            "isolation": obtained,
        },
        "warnings": warnings,
        "result": res,
    }


def _compute(
    inputs: dict[str, Any], model_id: str, memory_mb: int, isolation: str, out: Connection
) -> None:
    """Exécuté dans le processus enfant. Rend (statut, charge utile, secondes CPU)."""
    fem = model_id == "spec:fem"
    obtained = _isolate(memory_mb, files_mb=1024 if fem else 0)  # le mailleur écrit son .msh
    if obtained == "none" and isolation == "required":
        out.send(("error", "Calcul refusé : l'isolement réseau du calcul est indisponible.", 0.0))
        return
    start = time.process_time()
    try:
        if fem:
            payload = _fem_payload(FemStudy.model_validate(inputs["spec"]), obtained)
        elif model_id.startswith("spec:"):
            payload = _library_payload(
                simulate_spec(ModelSpec.model_validate(inputs["spec"])), obtained
            )
        else:
            payload = _library_payload(
                simulate(
                    LIBRARY[model_id],
                    inputs["parameters"],
                    inputs["initial_state"],
                    SolverSettings(**inputs["settings"]),
                ),
                obtained,
            )
        out.send(("done", payload, time.process_time() - start))
    except MemoryError:
        out.send(("error", "Mémoire maximale dépassée pendant le calcul.", 0.0))
    except (ParameterError, FemError, MeshError) as e:  # problème de l'étude : message utile
        text_ = "; ".join(e.problems) if isinstance(e, ParameterError) else str(e)
        out.send(("error", f"Calcul impossible : {text_}", 0.0))
    except Exception as e:  # le worker doit toujours rendre un statut, jamais rester muet
        out.send(("error", f"Erreur pendant le calcul : {type(e).__name__}.", 0.0))
        log.exception("Échec du calcul")


def _execute(run: SimulationRun) -> None:
    settings = get_settings()
    heavy = run.queue == "heavy"
    timeout = settings.run_timeout_heavy_s if heavy else settings.run_timeout_s
    receiver, sender = mp.Pipe(duplex=False)
    child = mp.get_context("spawn").Process(
        target=_compute,
        args=(
            run.inputs,
            run.model_id,
            settings.run_memory_heavy_mb if heavy else settings.run_memory_mb,
            settings.run_network_isolation,
            sender,
        ),
        daemon=True,
    )
    child.start()
    sender.close()
    ready = receiver.poll(timeout)
    crashed = False
    try:
        outcome = receiver.recv() if ready else None
    except EOFError:  # l'enfant est mort sans rien envoyer (plantage natif, processus tué)
        outcome, crashed = None, True
    if child.is_alive():
        child.kill()
    child.join(5)
    run.finished_at = now()
    if crashed:
        run.status = "failed"
        run.error = "Le processus de calcul s'est arrêté sans rendre de résultat."
        return
    if outcome is None:
        run.status = "timeout"
        run.error = (
            f"Calcul interrompu après {timeout:g} s (délai maximal). "
            "Réduisez l'horizon ou le nombre de points, ou essayez la méthode BDF."
        )
        return
    kind, payload, cpu = outcome
    run.cpu_seconds = cpu
    if kind == "error":
        run.status, run.error = "failed", payload
        return
    run.sim_core_version = payload["sim_core_version"]
    run.fingerprint = payload["fingerprint"]
    run.solver_report = payload["solver_report"]
    run.warnings = payload["warnings"]
    if payload["status"] == "converged":
        run.status, run.result = "succeeded", payload["result"]
    else:
        run.status, run.error = "failed", payload["message"]


def process_one(queues: tuple[str, ...] = QUEUES) -> uuid.UUID | None:
    """Réclame et exécute un run de ces files. Rend son identifiant, ou None si elles sont vides."""
    with open_session() as db:
        claimed = db.execute(
            text("SELECT run_id, org_id FROM claim_next_run(:q)"), {"q": list(queues)}
        ).one()
        db.commit()
    run_id: uuid.UUID | None = claimed.run_id
    org_id: uuid.UUID | None = claimed.org_id
    if run_id is None:
        return None
    with open_session() as db:
        set_tenant(db, user_id=None, org_id=org_id)
        run = db.get_one(SimulationRun, run_id)
        _execute(run)
        db.commit()
    log.info("Run %s : %s", run_id, run.status)
    return run_id


def reap_stale() -> int:
    with open_session() as db:
        reaped = db.scalar(
            text("SELECT reap_stale_runs(make_interval(secs => :s))"),
            # Le plus long délai possible : un run « heavy » en cours n'est pas bloqué.
            {"s": 2 * max(get_settings().run_timeout_s, get_settings().run_timeout_heavy_s) + 60},
        )
        db.commit()
    return reaped or 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Worker de simulation Matprocess")
    parser.add_argument("--queues", nargs="+", choices=QUEUES, default=list(QUEUES))
    queues = tuple(parser.parse_args().queues)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    log.info("Worker démarré, files : %s", ", ".join(queues))
    last_reap = 0.0
    while True:
        if time.monotonic() - last_reap > 60:
            if count := reap_stale():
                log.warning("%d run(s) bloqué(s) marqué(s) en échec", count)
            last_reap = time.monotonic()
        try:
            if process_one(queues) is None:
                time.sleep(1.0)
        except Exception:
            log.exception("Erreur du worker ; nouvelle tentative dans 5 s")
            time.sleep(5.0)


if __name__ == "__main__":
    main()
