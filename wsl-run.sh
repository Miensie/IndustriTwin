#!/bin/sh
# Lance une commande du backend dans WSL Ubuntu (Linux, comme la CI).
# Raison : le contrôle des applications de Windows bloque les modules compilés (psycopg, mypy).
# L'environnement Python vit dans ~/.venvs pour ne pas écraser le .venv Windows.
# Exemple : sh wsl-run.sh uv run pytest
set -e
export UV_PROJECT_ENVIRONMENT="$HOME/.venvs/industria-twin"
export PATH="$HOME/.local/bin:$PATH"
cd "$(dirname "$0")"
exec "$@"
