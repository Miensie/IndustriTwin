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

Prérequis : Python 3.14 et [uv](https://docs.astral.sh/uv/), Node.js 24, Docker (pour PostgreSQL, à partir de la phase 2).

```powershell
uv sync
uv run uvicorn industria_api.main:app --port 8000
```

```powershell
npm --prefix apps/web install
npm --prefix apps/web run dev
```

Ouvrir http://localhost:3000 : la page indique si l'API répond.

## Vérifications (identiques à la CI)

```powershell
uv run ruff check . ; uv run ruff format --check . ; uv run mypy packages/sim-core apps/api ; uv run pytest
```

```powershell
npm --prefix apps/web run lint ; npm --prefix apps/web run typecheck ; npm --prefix apps/web run build
```
