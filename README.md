# INDUSTRIA TWIN

Plateforme SaaS de jumeaux numériques industriels. MODEL. SIMULATE. PREDICT. OPTIMIZE.

Dossier de conception : [docs/00-synthese.md](docs/00-synthese.md).

## Structure

| Dossier | Contenu |
|---|---|
| `packages/sim-core` | Noyau scientifique pur (modèles, solveurs, unités) |
| `apps/api` | API FastAPI (monolithe modulaire) |
| `apps/web` | Application Next.js |
| `infra` | Services locaux (PostgreSQL) |

## Démarrer en local

Prérequis : Node.js 24 ; WSL2 Ubuntu avec Python 3.14, [uv](https://docs.astral.sh/uv/) et PostgreSQL 17 (voir [ADR 0002](docs/adr/0002-environnement-et-securite-phase-2.md) : le backend tourne dans WSL car Windows bloque les modules Python compilés).

1. Créer les rôles et bases (une fois) : `sudo -u postgres psql -v owner_pw=... -v app_pw=... -f infra/init-roles.sql` dans WSL, puis copier `.env.example` en `.env` avec ces mots de passe.
2. Dans WSL, depuis le dossier du projet :

```sh
sh wsl-run.sh uv sync
sh wsl-run.sh uv run alembic -c apps/api/alembic.ini upgrade head
sh wsl-run.sh uv run uvicorn industria_api.main:app --port 8000
# dans un second terminal : le worker qui exécute les simulations
sh wsl-run.sh uv run python -m industria_api.worker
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
