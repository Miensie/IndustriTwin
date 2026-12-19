"""Identité, organisations, projets, audit ; isolation par RLS.

Revision ID: 0001
Revises:
"""

from alembic import op

revision = "0001"
down_revision = None

# Rôle applicatif industria_app : sans BYPASSRLS (infra/init-roles.sql).
UPGRADE = """
CREATE EXTENSION IF NOT EXISTS citext;

CREATE FUNCTION app_user_id() RETURNS uuid LANGUAGE sql STABLE
  AS $$ SELECT nullif(current_setting('app.user_id', true), '')::uuid $$;
CREATE FUNCTION app_org_id() RETURNS uuid LANGUAGE sql STABLE
  AS $$ SELECT nullif(current_setting('app.org_id', true), '')::uuid $$;

CREATE TABLE users (
  id uuid PRIMARY KEY,
  email citext NOT NULL UNIQUE,
  name varchar(200) NOT NULL,
  password_hash text NOT NULL,
  email_verified_at timestamptz,
  locale varchar(5) NOT NULL DEFAULT 'fr',
  unit_system varchar(10) NOT NULL DEFAULT 'si',
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE sessions (
  id uuid PRIMARY KEY,
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  token_hash varchar(64) NOT NULL UNIQUE,
  active_org_id uuid,
  created_at timestamptz NOT NULL DEFAULT now(),
  last_seen_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL,
  ip inet,
  user_agent varchar(400)
);
CREATE INDEX ON sessions (user_id);

CREATE TABLE auth_tokens (
  id uuid PRIMARY KEY,
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  purpose varchar(20) NOT NULL CHECK (purpose IN ('verify_email', 'reset_password')),
  token_hash varchar(64) NOT NULL UNIQUE,
  expires_at timestamptz NOT NULL,
  used_at timestamptz
);
CREATE INDEX ON auth_tokens (user_id);

CREATE TABLE organizations (
  id uuid PRIMARY KEY,
  name varchar(200) NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE memberships (
  organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  role varchar(10) NOT NULL CHECK (role IN ('owner', 'admin', 'engineer', 'analyst', 'viewer')),
  invited_by uuid REFERENCES users(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, user_id)
);
CREATE INDEX ON memberships (user_id);

CREATE TABLE invitations (
  id uuid PRIMARY KEY,
  organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  email citext NOT NULL,
  role varchar(10) NOT NULL CHECK (role IN ('admin', 'engineer', 'analyst', 'viewer')),
  token_hash varchar(64) NOT NULL UNIQUE,
  invited_by uuid NOT NULL REFERENCES users(id),
  expires_at timestamptz NOT NULL,
  accepted_at timestamptz
);
CREATE INDEX ON invitations (organization_id);

CREATE TABLE projects (
  id uuid PRIMARY KEY,
  organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  name varchar(200) NOT NULL,
  sector varchar(40) NOT NULL,
  description text NOT NULL DEFAULT '',
  created_by uuid NOT NULL REFERENCES users(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  deleted_at timestamptz
);
CREATE INDEX ON projects (organization_id);

CREATE TABLE audit_events (
  id uuid PRIMARY KEY,
  organization_id uuid,
  actor_user_id uuid,
  action varchar(60) NOT NULL,
  target_type varchar(40),
  target_id varchar(80),
  subject citext,
  ip inet,
  metadata jsonb NOT NULL DEFAULT '{}',
  occurred_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON audit_events (organization_id, occurred_at);
CREATE INDEX ON audit_events (action, subject, occurred_at);
CREATE INDEX ON audit_events (action, ip, occurred_at);

-- Isolation entre organisations (en plus des contrôles applicatifs).
ALTER TABLE organizations ENABLE ROW LEVEL SECURITY;
CREATE POLICY org_read ON organizations FOR SELECT USING (
  id = app_org_id()
  OR id IN (SELECT organization_id FROM memberships WHERE user_id = app_user_id()));
CREATE POLICY org_insert ON organizations FOR INSERT WITH CHECK (id = app_org_id());
CREATE POLICY org_update ON organizations FOR UPDATE USING (id = app_org_id());
CREATE POLICY org_delete ON organizations FOR DELETE USING (id = app_org_id());

ALTER TABLE memberships ENABLE ROW LEVEL SECURITY;
-- Un utilisateur voit ses propres appartenances (liste de ses organisations) ; il ne peut
-- modifier que celles de l'organisation courante.
CREATE POLICY membership_read ON memberships FOR SELECT
  USING (organization_id = app_org_id() OR user_id = app_user_id());
CREATE POLICY membership_insert ON memberships FOR INSERT
  WITH CHECK (organization_id = app_org_id());
CREATE POLICY membership_update ON memberships FOR UPDATE
  USING (organization_id = app_org_id()) WITH CHECK (organization_id = app_org_id());
CREATE POLICY membership_delete ON memberships FOR DELETE USING (organization_id = app_org_id());

ALTER TABLE invitations ENABLE ROW LEVEL SECURITY;
CREATE POLICY invitation_tenant ON invitations
  USING (organization_id = app_org_id()) WITH CHECK (organization_id = app_org_id());

ALTER TABLE projects ENABLE ROW LEVEL SECURITY;
CREATE POLICY project_tenant ON projects
  USING (organization_id = app_org_id()) WITH CHECK (organization_id = app_org_id());

ALTER TABLE audit_events ENABLE ROW LEVEL SECURITY;
CREATE POLICY audit_read ON audit_events FOR SELECT USING (organization_id = app_org_id());
CREATE POLICY audit_insert ON audit_events FOR INSERT
  WITH CHECK (organization_id IS NULL OR organization_id = app_org_id());

-- Accès contrôlés hors contexte d'organisation, exposés par des fonctions étroites.
CREATE FUNCTION invitation_org(p_token_hash text) RETURNS uuid
  LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
  AS $$ SELECT organization_id FROM invitations
        WHERE token_hash = p_token_hash AND accepted_at IS NULL AND expires_at > now() $$;

CREATE FUNCTION login_failures(p_email citext, p_ip inet, p_since timestamptz,
                               OUT by_email integer, OUT by_ip integer)
  LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
  AS $$ SELECT count(*) FILTER (WHERE subject = p_email)::integer,
               count(*) FILTER (WHERE ip = p_ip)::integer
          FROM audit_events
         WHERE action = 'auth.login_failed' AND occurred_at >= p_since
           AND (subject = p_email OR ip = p_ip) $$;

REVOKE ALL ON FUNCTION invitation_org(text), login_failures(citext, inet, timestamptz) FROM PUBLIC;

GRANT USAGE ON SCHEMA public TO industria_app;
GRANT SELECT, INSERT, UPDATE, DELETE
  ON users, sessions, auth_tokens, organizations, memberships, invitations, projects
  TO industria_app;
-- Journal d'audit en ajout seul : ni UPDATE ni DELETE pour l'application.
GRANT SELECT, INSERT ON audit_events TO industria_app;
GRANT EXECUTE ON FUNCTION app_user_id(), app_org_id(), invitation_org(text),
  login_failures(citext, inet, timestamptz) TO industria_app;
"""

DOWNGRADE = """
DROP TABLE audit_events, projects, invitations, memberships, organizations, auth_tokens,
  sessions, users;
DROP FUNCTION invitation_org(text), login_failures(citext, inet, timestamptz),
  app_user_id(), app_org_id();
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
