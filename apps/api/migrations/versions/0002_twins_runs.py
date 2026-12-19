"""Jumeaux, versions immuables, scénarios, runs et file de jobs.

Revision ID: 0002
Revises: 0001
"""

from alembic import op

revision = "0002"
down_revision = "0001"

# Les définitions de modèles ne sont pas copiées en base : sim-core en est la source unique et
# chaque version de modèle y est figée ; les tables référencent (model_id, model_version).
UPGRADE = """
CREATE TABLE twins (
  id uuid PRIMARY KEY,
  organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  project_id uuid NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  name varchar(200) NOT NULL,
  model_id varchar(80) NOT NULL,
  created_by uuid NOT NULL REFERENCES users(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  deleted_at timestamptz
);
CREATE INDEX ON twins (organization_id, project_id);

-- Immuable : l'application peut insérer et lire, jamais modifier ni supprimer.
CREATE TABLE twin_versions (
  id uuid PRIMARY KEY,
  organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  twin_id uuid NOT NULL REFERENCES twins(id) ON DELETE CASCADE,
  number integer NOT NULL,
  model_id varchar(80) NOT NULL,
  model_version varchar(20) NOT NULL,
  parameters jsonb NOT NULL,
  initial_state jsonb NOT NULL,
  comment varchar(500) NOT NULL DEFAULT '',
  created_by uuid NOT NULL REFERENCES users(id),
  created_at timestamptz NOT NULL,
  UNIQUE (twin_id, number)
);

CREATE TABLE scenarios (
  id uuid PRIMARY KEY,
  organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  twin_version_id uuid NOT NULL REFERENCES twin_versions(id) ON DELETE CASCADE,
  name varchar(200) NOT NULL,
  overrides jsonb NOT NULL,
  initial_state jsonb NOT NULL,
  settings jsonb NOT NULL,
  created_by uuid NOT NULL REFERENCES users(id),
  created_at timestamptz NOT NULL
);
CREATE INDEX ON scenarios (organization_id, twin_version_id);

CREATE TABLE simulation_runs (
  id uuid PRIMARY KEY,
  organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  scenario_id uuid NOT NULL REFERENCES scenarios(id) ON DELETE CASCADE,
  status varchar(10) NOT NULL
    CHECK (status IN ('queued', 'running', 'succeeded', 'failed', 'timeout')),
  inputs jsonb NOT NULL,          -- instantané complet : le run reste rejouable
  model_id varchar(80) NOT NULL,
  model_version varchar(20) NOT NULL,
  sim_core_version varchar(20),
  fingerprint varchar(64),
  solver_report jsonb,
  warnings jsonb,
  result jsonb,                   -- shortcut : séries en JSONB ; stockage objet (Parquet) quand
                                  -- les volumes l'exigeront (docs/02 §6)
  error text,
  cpu_seconds double precision,
  requested_by uuid NOT NULL REFERENCES users(id),
  queued_at timestamptz NOT NULL,
  started_at timestamptz,
  finished_at timestamptz
);
CREATE INDEX ON simulation_runs (organization_id, scenario_id);
CREATE INDEX ON simulation_runs (queued_at) WHERE status = 'queued';

ALTER TABLE twins ENABLE ROW LEVEL SECURITY;
CREATE POLICY twin_tenant ON twins
  USING (organization_id = app_org_id()) WITH CHECK (organization_id = app_org_id());
ALTER TABLE twin_versions ENABLE ROW LEVEL SECURITY;
CREATE POLICY twin_version_tenant ON twin_versions
  USING (organization_id = app_org_id()) WITH CHECK (organization_id = app_org_id());
ALTER TABLE scenarios ENABLE ROW LEVEL SECURITY;
CREATE POLICY scenario_tenant ON scenarios
  USING (organization_id = app_org_id()) WITH CHECK (organization_id = app_org_id());
ALTER TABLE simulation_runs ENABLE ROW LEVEL SECURITY;
CREATE POLICY run_tenant ON simulation_runs
  USING (organization_id = app_org_id()) WITH CHECK (organization_id = app_org_id());

-- Le worker réclame le prochain run sans contexte d'organisation : fonction étroite qui le passe
-- en « running » et rend son organisation, pour poursuivre ensuite sous RLS.
CREATE FUNCTION claim_next_run(OUT run_id uuid, OUT org_id uuid)
  LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp
  AS $$
    UPDATE simulation_runs SET status = 'running', started_at = now()
     WHERE id = (SELECT id FROM simulation_runs WHERE status = 'queued'
                  ORDER BY queued_at FOR UPDATE SKIP LOCKED LIMIT 1)
    RETURNING id, organization_id $$;

-- Runs restés « running » (worker arrêté brutalement) : marqués en échec, jamais perdus en silence.
CREATE FUNCTION reap_stale_runs(p_older_than interval) RETURNS integer
  LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp
  AS $$
    WITH reaped AS (
      UPDATE simulation_runs SET status = 'failed', finished_at = now(),
             error = 'Le worker s''est arrêté pendant le calcul. Relancez le run.'
       WHERE status = 'running' AND started_at < now() - p_older_than
      RETURNING 1)
    SELECT count(*)::integer FROM reaped $$;

REVOKE ALL ON FUNCTION claim_next_run(), reap_stale_runs(interval) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION claim_next_run(), reap_stale_runs(interval) TO industria_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON twins, scenarios, simulation_runs TO industria_app;
GRANT SELECT, INSERT ON twin_versions TO industria_app;
"""

DOWNGRADE = """
DROP FUNCTION claim_next_run(), reap_stale_runs(interval);
DROP TABLE simulation_runs, scenarios, twin_versions, twins;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
