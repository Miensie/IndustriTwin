"""Source de chaque valeur d'une version d'étude (tranche 1.1).

``sources`` : {nom: {"source": ..., "reference": ...}}. Une valeur absente est traitée comme
illustrative : les versions antérieures restent donc au statut « exploratoire ».

Revision ID: 0004
Revises: 0003
"""

from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    op.execute("ALTER TABLE study_versions ADD COLUMN sources jsonb NOT NULL DEFAULT '{}'")


def downgrade() -> None:
    op.execute("ALTER TABLE study_versions DROP COLUMN sources")
