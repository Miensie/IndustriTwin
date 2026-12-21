"""Pivot Matprocess (ADR 0003) : les jumeaux deviennent des études.

Renommage seulement : aucune donnée n'est modifiée. Les droits (GRANT) et les politiques RLS
suivent les tables renommées.

Revision ID: 0003
Revises: 0002
"""

from alembic import op

revision = "0003"
down_revision = "0002"

UPGRADE = """
ALTER TABLE twins RENAME TO studies;
ALTER POLICY twin_tenant ON studies RENAME TO study_tenant;

ALTER TABLE twin_versions RENAME TO study_versions;
ALTER TABLE study_versions RENAME COLUMN twin_id TO study_id;
ALTER POLICY twin_version_tenant ON study_versions RENAME TO study_version_tenant;

ALTER TABLE scenarios RENAME COLUMN twin_version_id TO study_version_id;
"""

DOWNGRADE = """
ALTER TABLE scenarios RENAME COLUMN study_version_id TO twin_version_id;

ALTER POLICY study_version_tenant ON study_versions RENAME TO twin_version_tenant;
ALTER TABLE study_versions RENAME COLUMN study_id TO twin_id;
ALTER TABLE study_versions RENAME TO twin_versions;

ALTER POLICY study_tenant ON studies RENAME TO twin_tenant;
ALTER TABLE studies RENAME TO twins;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
