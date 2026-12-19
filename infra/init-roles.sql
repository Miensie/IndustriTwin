-- Rôles et bases PostgreSQL (développement et CI). À exécuter en superutilisateur :
--   psql -v owner_pw=... -v app_pw=... -f infra/init-roles.sql
-- industria_owner : propriétaire du schéma, utilisé seulement pour les migrations.
-- industria_app   : rôle de l'application, sans BYPASSRLS ni droits de structure.
CREATE ROLE industria_owner LOGIN PASSWORD :'owner_pw' NOSUPERUSER NOCREATEROLE NOBYPASSRLS;
CREATE ROLE industria_app LOGIN PASSWORD :'app_pw' NOSUPERUSER NOCREATEROLE NOCREATEDB NOBYPASSRLS;
CREATE DATABASE industria OWNER industria_owner;
CREATE DATABASE industria_test OWNER industria_owner;
\c industria
REVOKE ALL ON SCHEMA public FROM PUBLIC;
ALTER SCHEMA public OWNER TO industria_owner;
\c industria_test
REVOKE ALL ON SCHEMA public FROM PUBLIC;
ALTER SCHEMA public OWNER TO industria_owner;
