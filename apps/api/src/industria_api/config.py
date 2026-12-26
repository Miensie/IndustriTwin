"""Configuration lue dans l'environnement (et .env en local). Aucun secret dans le code."""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    session_cookie_name: str = "it_session"
    cookie_secure: bool = True  # False uniquement en développement HTTP local
    session_absolute_days: int = 30
    session_idle_days: int = 7
    verify_email_minutes: int = 60 * 24
    reset_password_minutes: int = 30
    invitation_days: int = 7
    app_base_url: str = "http://localhost:3000"  # pour les liens envoyés par e-mail
    mail_outbox: str | None = None  # dossier où déposer les e-mails : tests e2e, jamais en prod
    login_max_failures: int = 5  # par compte et par IP, sur la fenêtre ci-dessous
    login_window_minutes: int = 15
    run_timeout_s: float = 60.0  # délai dur par run (docs/03 §5)
    run_memory_mb: int = 1024  # mémoire max du processus de calcul
    # File « heavy » (éléments finis) : maillage et solveurs creux demandent plus (docs/08 : D6
    # en moins de 10 min). Valeurs à ajuster après mesure en production.
    run_timeout_heavy_s: float = 600.0
    run_memory_heavy_mb: int = 4096
    max_active_runs_per_org: int = 3  # runs en file ou en cours, par organisation
    # Processus de calcul coupé du réseau (espace de noms Linux). « best_effort » : calcul quand
    # même si le noyau le refuse (développement, CI) ; l'isolement obtenu est noté dans le run.
    run_network_isolation: Literal["required", "best_effort"] = "required"
    # Copilote (docs/v2-simulation/06) : sans clé, le copilote répond « non configuré ».
    # Le nom du modèle choisit le fournisseur : gemini-* (Google) ou claude-* (Anthropic).
    copilot_model: str = "gemini-3.8-flash"
    gemini_api_key: str | None = None
    gemini_url: str = "https://generativelanguage.googleapis.com/v1beta/models"
    anthropic_api_key: str | None = None
    anthropic_url: str = "https://api.anthropic.com/v1/messages"  # remplacée en test e2e
    copilot_max_steps: int = 12  # appels au modèle par message de l'utilisateur


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # valeurs fournies par l'environnement
