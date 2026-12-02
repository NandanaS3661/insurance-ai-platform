-- Included by init.sql while connected to one service database.
-- The schema belongs to <svc>_migrator; objects it creates are usable (DML only) by <svc>_app.
SELECT regexp_replace(current_database(), '_db$', '') AS svc \gset

SELECT format('ALTER SCHEMA public OWNER TO %I', :'svc' || '_migrator') \gexec
SELECT format('REVOKE CREATE ON SCHEMA public FROM PUBLIC') \gexec
SELECT format('GRANT USAGE ON SCHEMA public TO %I', :'svc' || '_app') \gexec
SELECT format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO %I',
              :'svc' || '_migrator', :'svc' || '_app') \gexec
SELECT format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO %I',
              :'svc' || '_migrator', :'svc' || '_app') \gexec
SELECT format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public GRANT EXECUTE ON FUNCTIONS TO %I',
              :'svc' || '_migrator', :'svc' || '_app') \gexec
-- pgcrypto must be created by a superuser before the migrator's first migration.
CREATE EXTENSION IF NOT EXISTS pgcrypto;
