"""Études décrites par une spécification complète (tranche 1.9a).

``spec`` : ModelSpec de sim-core (noyaux 1D, cinétique) ou FemStudy d'engine-fem, validée à
l'écriture. NULL pour les études de la bibliothèque, décrites par paramètres et état initial.

Revision ID: 0006
Revises: 0005
"""

from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    op.execute("ALTER TABLE study_versions ADD COLUMN spec jsonb")


def downgrade() -> None:
    op.execute("ALTER TABLE study_versions DROP COLUMN spec")
