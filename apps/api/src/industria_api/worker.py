"""Worker de simulation : python -m industria_api.worker

Réclame les runs en file (PostgreSQL, SKIP LOCKED) et exécute chacun dans un processus séparé,
avec délai dur et limite mémoire. Aucun calcul n'a lieu dans le processus de l'API.
"""

import logging
import multiprocessing as mp
import time
import uuid
from multiprocessing.connection import Connection
from typing import Any

from sim_core.models import LIBRARY
from sim_core.solver import SolverSettings, simulate
from sqlalchemy import text

from industria_api.config import get_settings
from industria_api.db import open_session, set_tenant
from industria_api.deps import now
from industria_api.tables import SimulationRun

log = logging.getLogger("industria.worker")


def _compute(inputs: dict[str, Any], model_id: str, memory_mb: int, out: Connection) -> None:
    """Exécuté dans le processus enfant. Rend (statut, charge utile, secondes CPU)."""
    try:
        import resource  # Linux uniquement : la production et la CI tournent sous Linux

        limit = memory_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    except ImportError, ValueError, OSError:
        pass
    start = time.process_time()
    try:
        result = simulate(
            LIBRARY[model_id],
            inputs["parameters"],
            inputs["initial_state"],
            SolverSettings(**inputs["settings"]),
        )
        payload = {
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
            },
            "warnings": [{"variable": w.variable, "message": w.message} for w in result.warnings],
            "result": {
                # Modèle stationnaire : profils le long de x et grandeurs scalaires.
                **(
                    {"position_m": result.position_m.tolist(), "outputs": dict(result.outputs)}
                    if result.position_m is not None
                    else {"time_s": result.time_s.tolist()}
                ),
                "series": {k: v.tolist() for k, v in result.series.items()},
                "units": dict(result.units),
            },
        }
        out.send(("done", payload, time.process_time() - start))
    except MemoryError:
        out.send(("error", "Mémoire maximale dépassée pendant le calcul.", 0.0))
    except Exception as e:  # le worker doit toujours rendre un statut, jamais rester muet
        out.send(("error", f"Erreur pendant le calcul : {type(e).__name__}.", 0.0))
        log.exception("Échec du calcul")


def _execute(run: SimulationRun) -> None:
    settings = get_settings()
    receiver, sender = mp.Pipe(duplex=False)
    child = mp.get_context("spawn").Process(
        target=_compute,
        args=(run.inputs, run.model_id, settings.run_memory_mb, sender),
        daemon=True,
    )
    child.start()
    sender.close()
    ready = receiver.poll(settings.run_timeout_s)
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
            f"Calcul interrompu après {settings.run_timeout_s:g} s (délai maximal). "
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


def process_one() -> uuid.UUID | None:
    """Réclame et exécute un run. Rend son identifiant, ou None si la file est vide."""
    with open_session() as db:
        claimed = db.execute(text("SELECT run_id, org_id FROM claim_next_run()")).one()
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
            {"s": 2 * get_settings().run_timeout_s + 60},
        )
        db.commit()
    return reaped or 0


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    log.info("Worker démarré")
    last_reap = 0.0
    while True:
        if time.monotonic() - last_reap > 60:
            if count := reap_stale():
                log.warning("%d run(s) bloqué(s) marqué(s) en échec", count)
            last_reap = time.monotonic()
        try:
            if process_one() is None:
                time.sleep(1.0)
        except Exception:
            log.exception("Erreur du worker ; nouvelle tentative dans 5 s")
            time.sleep(5.0)


if __name__ == "__main__":
    main()
