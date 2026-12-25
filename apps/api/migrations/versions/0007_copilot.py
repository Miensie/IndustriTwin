"""Copilote (tranche 1.10a) : conversations et journal des actions de l'agent.

``messages`` : la conversation au format de l'API du modèle de langage (blocs texte, appels
d'outils et leurs résultats), relue telle quelle au tour suivant. Une conversation n'est visible
que de son auteur. ``agent_actions`` : une ligne par appel d'outil (entrée, sortie, statut) ;
« pending » attend la confirmation de l'utilisateur (lancement d'un run).

Revision ID: 0007
Revises: 0006
"""

from alembic import op

revision = "0007"
down_revision = "0006"

UPGRADE = """
CREATE TABLE copilot_conversations (
  id uuid PRIMARY KEY,
  organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  messages jsonb NOT NULL DEFAULT '[]',
  input_tokens integer NOT NULL DEFAULT 0,
  output_tokens integer NOT NULL DEFAULT 0,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON copilot_conversations (organization_id, user_id, updated_at);

CREATE TABLE agent_actions (
  id uuid PRIMARY KEY,
  organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  conversation_id uuid NOT NULL REFERENCES copilot_conversations(id) ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  tool varchar(60) NOT NULL,
  input jsonb NOT NULL,
  output jsonb,
  status varchar(10) NOT NULL
    CHECK (status IN ('done', 'error', 'pending', 'confirmed', 'cancelled')),
  created_at timestamptz NOT NULL DEFAULT now(),
  decided_at timestamptz
);
CREATE INDEX ON agent_actions (organization_id, conversation_id, created_at);

ALTER TABLE copilot_conversations ENABLE ROW LEVEL SECURITY;
CREATE POLICY conversation_owner ON copilot_conversations
  USING (organization_id = app_org_id() AND user_id = app_user_id())
  WITH CHECK (organization_id = app_org_id() AND user_id = app_user_id());
ALTER TABLE agent_actions ENABLE ROW LEVEL SECURITY;
CREATE POLICY agent_action_owner ON agent_actions
  USING (organization_id = app_org_id() AND user_id = app_user_id())
  WITH CHECK (organization_id = app_org_id() AND user_id = app_user_id());
GRANT SELECT, INSERT, UPDATE ON copilot_conversations, agent_actions TO industria_app;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute("DROP TABLE agent_actions; DROP TABLE copilot_conversations")
