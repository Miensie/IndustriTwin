"""Files de calcul par moteur (tranche 1.6).

« fast » : bibliothèque 0D, noyaux 1D, cinétique. « heavy » : éléments finis 3D, calages et
Monte-Carlo (à partir de la tranche 1.8). Chaque worker sert une ou plusieurs files : un run
long ne bloque pas les runs courts tant qu'un worker reste dédié à « fast ».

Revision ID: 0005
Revises: 0004
"""

from alembic import op

revision = "0005"
down_revision = "0004"

UPGRADE = """
ALTER TABLE simulation_runs ADD COLUMN queue varchar(10) NOT NULL DEFAULT 'fast'
  CHECK (queue IN ('fast', 'heavy'));
DROP INDEX IF EXISTS simulation_runs_queued_at_idx;
CREATE INDEX ON simulation_runs (queue, queued_at) WHERE status = 'queued';
DROP FUNCTION claim_next_run();
CREATE FUNCTION claim_next_run(p_queues text[], OUT run_id uuid, OUT org_id uuid)
  LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp
  AS $$
    UPDATE simulation_runs SET status = 'running', started_at = now()
     WHERE id = (SELECT id FROM simulation_runs WHERE status = 'queued' AND queue = ANY(p_queues)
                  ORDER BY queued_at FOR UPDATE SKIP LOCKED LIMIT 1)
    RETURNING id, organization_id $$;
REVOKE ALL ON FUNCTION claim_next_run(text[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION claim_next_run(text[]) TO industria_app;
"""

DOWNGRADE = """
DROP FUNCTION claim_next_run(text[]);
CREATE FUNCTION claim_next_run(OUT run_id uuid, OUT org_id uuid)
  LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp
  AS $$
    UPDATE simulation_runs SET status = 'running', started_at = now()
     WHERE id = (SELECT id FROM simulation_runs WHERE status = 'queued'
                  ORDER BY queued_at FOR UPDATE SKIP LOCKED LIMIT 1)
    RETURNING id, organization_id $$;
REVOKE ALL ON FUNCTION claim_next_run() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION claim_next_run() TO industria_app;
DROP INDEX simulation_runs_queue_queued_at_idx;
CREATE INDEX ON simulation_runs (queued_at) WHERE status = 'queued';
ALTER TABLE simulation_runs DROP COLUMN queue;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
