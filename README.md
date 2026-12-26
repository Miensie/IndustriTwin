# Matprocess | simulation des matériaux et des procédés assistée par IA

Anciennement INDUSTRIA TWIN (jumeaux numériques industriels), réorienté le 2026-12-21 : voir [ADR 0003](docs/adr/0003-pivot-matprocess.md).

Dossier de conception : [docs/v2-simulation/00-synthese.md](docs/v2-simulation/00-synthese.md). L'ancien dossier ([docs/00-synthese.md](docs/00-synthese.md)) reste comme historique.

## Structure

| Dossier | Contenu |
|---|---|
| `packages/sim-core` | Noyau scientifique pur (modèles, solveurs, unités) |
| `apps/api` | API FastAPI (monolithe modulaire) |
| `apps/web` | Application Next.js |
| `infra` | Services locaux (PostgreSQL) |

## Démarrer en local

Prérequis : Node.js 24 ; WSL2 Ubuntu avec Python 3.14, Pango (rendu des rapports PDF : `sudo apt install libpango-1.0-0 libpangoft2-1.0-0 fonts-dejavu-core`), les bibliothèques du mailleur Gmsh (`sudo apt install libglu1-mesa libxcursor1 libxft2 libxinerama1 libxrender1 libxi6`), [uv](https://docs.astral.sh/uv/) et PostgreSQL 17 (voir [ADR 0002](docs/adr/0002-environnement-et-securite-phase-2.md) : le backend tourne dans WSL car Windows bloque les modules Python compilés).

1. Créer les rôles et bases (une fois) : `sudo -u postgres psql -v owner_pw=... -v app_pw=... -f infra/init-roles.sql` dans WSL, puis copier `.env.example` en `.env` avec ces mots de passe.
2. Dans WSL, depuis le dossier du projet :

```sh
sh wsl-run.sh uv sync
sh wsl-run.sh uv run alembic -c apps/api/alembic.ini upgrade head
sh wsl-run.sh uv run uvicorn industria_api.main:app --port 8000
# dans un second terminal : le worker qui exécute les simulations
sh wsl-run.sh uv run python -m industria_api.worker
# en production : un worker par file, pour qu'un calcul long ne bloque pas les runs courts
#   ... -m industria_api.worker --queues fast
#   ... -m industria_api.worker --queues heavy
```

3. Sous Windows :

```powershell
npm --prefix apps/web install
npm --prefix apps/web run dev
```

Ouvrir http://localhost:3000. En développement, les e-mails (vérification, réinitialisation, invitations) s'affichent dans la console de l'API.

## Vérifications (identiques à la CI)

Dans WSL :

```sh
sh wsl-run.sh uv run ruff check . && sh wsl-run.sh uv run ruff format --check . && sh wsl-run.sh uv run mypy packages/sim-core apps/api && sh wsl-run.sh uv run pytest
```

Sous Windows :

```powershell
npm --prefix apps/web run lint ; npm --prefix apps/web run typecheck ; npm --prefix apps/web run build
```

## Tests de bout en bout (Playwright + axe-core)

Le test parcourt l'application dans un navigateur (inscription, jumeau, deux scénarios, comparaison, exports) et échoue s'il trouve une violation d'accessibilité « serious » ou « critical », en thème clair et en thème sombre.

1. Ajouter `MAIL_OUTBOX=.outbox` au `.env` : l'API dépose alors les e-mails dans ce dossier, où le test lit le lien de vérification.
2. Lancer l'API, le worker et le site (voir plus haut).
3. Sous Windows (le test utilise Edge, déjà installé) :

```powershell
npm --prefix apps/web run e2e
```

Banc d'essai du copilote (avec `GEMINI_API_KEY`, ou `ANTHROPIC_API_KEY` et `COPILOT_MODEL=claude-sonnet-5-6`) : `uv run pytest apps/api/tests/bench_copilot.py -k D1` pour un cas, sans `-k` pour tous. Le bilan et le coût estimé sont écrits dans `bench-copilote.md` ; `BENCH_MAX_USD` (5 par défaut) limite la dépense estimée. Avec l'offre gratuite de Google, un quota épuisé fait sauter les cas suivants : les relancer plus tard avec `-k`, le bilan se complète.

Le parcours du copilote est ignoré par défaut. Pour l'inclure, lancer l'API avec `COPILOT_MODEL=claude-sonnet-5-6`, `ANTHROPIC_API_KEY=factice` et `ANTHROPIC_URL=http://127.0.0.1:8099/v1/messages`, et le test avec `E2E_COPILOT=1` : le test joue alors un modèle de langage scripté sur ce port.

Si le site n'écoute pas sur le port 3000, définir `E2E_BASE_URL` (par exemple `http://localhost:3001`).
