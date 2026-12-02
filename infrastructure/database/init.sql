-- Creates one database and two roles per service (SDD §1.6, §12.9).
--   <svc>_migrator : owns the database and schema, runs Alembic (DDL)
--   <svc>_app      : used by the running service (DML only; append-only tables are restricted by migrations)
-- No role can connect to another service's database.
--
-- Run with psql variables holding the passwords (see init.sh), e.g.
--   psql -v identity_migrator_pw=... -v identity_app_pw=... -f init.sql
-- The script is idempotent: existing roles/databases are left in place (passwords are re-applied).

\set ON_ERROR_STOP on

SELECT format('CREATE ROLE %I LOGIN', r) FROM unnest(ARRAY[
  'identity_migrator','identity_app','product_migrator','product_app','agent_migrator','agent_app',
  'application_migrator','application_app','policy_claims_migrator','policy_claims_app','ai_migrator','ai_app'
]) AS r WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r)
\gexec

ALTER ROLE identity_migrator      PASSWORD :'identity_migrator_pw';
ALTER ROLE identity_app           PASSWORD :'identity_app_pw';
ALTER ROLE product_migrator       PASSWORD :'product_migrator_pw';
ALTER ROLE product_app            PASSWORD :'product_app_pw';
ALTER ROLE agent_migrator         PASSWORD :'agent_migrator_pw';
ALTER ROLE agent_app              PASSWORD :'agent_app_pw';
ALTER ROLE application_migrator   PASSWORD :'application_migrator_pw';
ALTER ROLE application_app        PASSWORD :'application_app_pw';
ALTER ROLE policy_claims_migrator PASSWORD :'policy_claims_migrator_pw';
ALTER ROLE policy_claims_app      PASSWORD :'policy_claims_app_pw';
ALTER ROLE ai_migrator            PASSWORD :'ai_migrator_pw';
ALTER ROLE ai_app                 PASSWORD :'ai_app_pw';

SELECT format('CREATE DATABASE %I OWNER %I', d || '_db', d || '_migrator')
FROM unnest(ARRAY['identity','product','agent','application','policy_claims','ai']) AS d
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = d || '_db')
\gexec

SELECT format('REVOKE ALL ON DATABASE %I FROM PUBLIC; GRANT CONNECT, TEMPORARY ON DATABASE %I TO %I;',
              d || '_db', d || '_db', d || '_app')
FROM unnest(ARRAY['identity','product','agent','application','policy_claims','ai']) AS d
\gexec

-- Per-database schema ownership and default privileges for the app role.
\connect identity_db
\ir grants.sql
\connect product_db
\ir grants.sql
\connect agent_db
\ir grants.sql
\connect application_db
\ir grants.sql
\connect policy_claims_db
\ir grants.sql
\connect ai_db
\ir grants.sql
