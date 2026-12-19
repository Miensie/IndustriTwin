"""Les migrations s'exécutent avec le rôle propriétaire (DATABASE_ADMIN_URL), jamais avec le
rôle applicatif."""

from alembic import context
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import create_engine


class AdminSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_admin_url: str


url = context.config.attributes.get("url") or AdminSettings().database_admin_url  # type: ignore[call-arg]
with create_engine(url).connect() as connection:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
    connection.commit()
