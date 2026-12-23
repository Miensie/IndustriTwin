"""Régénère apps/web/src/lib/spec-templates.json, les modèles de départ de l'éditeur, à partir des
spécifications validées par les tests : uv run python scripts/gen_spec_templates.py
(un test de l'API vérifie qu'ils restent acceptés).
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]


def main() -> None:
    sys.path[:0] = [str(ROOT / "packages/sim-core/tests"), str(ROOT / "packages/engine-fem/tests")]
    from sim_core.spec import MassBoundary, Threshold
    from test_calibration import chain
    from test_study import d5, d6
    from test_transport1d_heat import spec as granule
    from test_transport1d_mass import TAU, q, spec

    d1 = granule(threshold=Threshold(position=q(0.0, "m"), value=q(60.0, "degC")), horizon=40.0)
    d1 = d1.model_copy(update={"study": d1.study.model_copy(update={"n_points": 201})})

    liquid = MassBoundary(
        kind="reservoir",
        depth=q(2.0, "mm"),
        partition=q(0.5, "dimensionless"),
        initial=q(0.0, "mol/m**3"),
    )
    templates = [
        {
            "id": "granule",
            "title": "Refroidissement d'un granulé de PE dans l'eau (D1)",
            "description": "Conduction 1D dans une sphère : le cœur passe sous 60 °C (§5.4).",
            "spec": d1.model_dump(mode="json"),
        },
        {
            "id": "cinetique",
            "title": "Cinétique : réactions consécutives A → B → C",
            "description": "Réseau de réactions en milieu homogène (cours §4.3).",
            "spec": chain(2e-3, 5e-4).model_dump(mode="json"),
        },
        {
            "id": "migration",
            "title": "Migration d'un additif d'un film vers un liquide (D2)",
            "description": "Diffusion 1D dans un film de 100 µm, partage avec le liquide (§6.2).",
            "spec": spec(horizon=10 * TAU, outer=liquid).model_dump(mode="json"),
        },
        {
            "id": "moule",
            "title": "Refroidissement d'une pièce dans son moule (D5)",
            "description": "Chaleur transitoire 2D, canaux, temps d'éjection (cours §12.3).",
            "spec": d5(20.0).model_dump(mode="json"),
        },
        {
            "id": "patte",
            "title": "Contraintes thermiques dans une patte en aluminium (D6)",
            "description": "Chaleur stationnaire 3D puis élasticité avec dilatation (§12.4).",
            "spec": d6(0.004).model_dump(mode="json"),
        },
    ]
    out = ROOT / "apps/web/src/lib/spec-templates.json"
    out.write_text(json.dumps(templates, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
