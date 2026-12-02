"""Identity tables: users, profiles, refresh_tokens (SDD §2.4, verbatim DDL).

Revision ID: 0002
Revises: 0001
"""

from alembic import op

from insurance_shared.common.technical_tables import run_sql_script

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

UPGRADE_SQL = r"""
CREATE TABLE users (
  id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  email                TEXT NOT NULL,
  password_hash        TEXT NOT NULL,
  role                 TEXT NOT NULL,
  status               TEXT NOT NULL DEFAULT 'ACTIVE',
  must_change_password BOOLEAN NOT NULL DEFAULT false,
  failed_login_count   INTEGER NOT NULL DEFAULT 0,
  locked_until         TIMESTAMPTZ NULL,
  last_login_at        TIMESTAMPTZ NULL,
  password_changed_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
  is_synthetic         BOOLEAN NOT NULL DEFAULT true,
  created_by           UUID NULL REFERENCES users(id),
  version              INTEGER NOT NULL DEFAULT 1,
  created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
  deleted_at           TIMESTAMPTZ NULL,
  CONSTRAINT ck_users_email_lower  CHECK (email = lower(email)),
  CONSTRAINT ck_users_email_format CHECK (email ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$' AND length(email) <= 254),
  CONSTRAINT ck_users_role         CHECK (role IN ('CLIENT','AGENT','ADMIN')),
  CONSTRAINT ck_users_status       CHECK (status IN ('ACTIVE','LOCKED','DISABLED')),
  CONSTRAINT ck_users_failed       CHECK (failed_login_count >= 0)
);
CREATE UNIQUE INDEX uq_users_email_active ON users (email) WHERE deleted_at IS NULL;
CREATE INDEX ix_users_role_status ON users (role, status) WHERE deleted_at IS NULL;
CREATE INDEX ix_users_created_at  ON users (created_at DESC);
CREATE TRIGGER trg_users_updated BEFORE UPDATE ON users
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE profiles (
  user_id        UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  full_name      TEXT NOT NULL,
  phone          TEXT NULL,
  date_of_birth  DATE NULL,
  address_line1  TEXT NULL,
  address_line2  TEXT NULL,
  city           TEXT NULL,
  state          TEXT NULL,
  postal_code    TEXT NULL,
  country_code   CHAR(2) NULL,
  version        INTEGER NOT NULL DEFAULT 1,
  created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT ck_profiles_name    CHECK (char_length(full_name) BETWEEN 2 AND 120),
  CONSTRAINT ck_profiles_phone   CHECK (phone IS NULL OR phone ~ '^\+[1-9][0-9]{7,14}$'),
  CONSTRAINT ck_profiles_dob     CHECK (date_of_birth IS NULL OR date_of_birth < CURRENT_DATE),
  CONSTRAINT ck_profiles_country CHECK (country_code IS NULL OR country_code ~ '^[A-Z]{2}$'),
  CONSTRAINT ck_profiles_lengths CHECK (
    coalesce(char_length(address_line1),0) <= 200 AND coalesce(char_length(address_line2),0) <= 200 AND
    coalesce(char_length(city),0) <= 100 AND coalesce(char_length(state),0) <= 100 AND
    coalesce(char_length(postal_code),0) <= 20)
);
CREATE INDEX ix_profiles_full_name ON profiles (lower(full_name));
CREATE TRIGGER trg_profiles_updated BEFORE UPDATE ON profiles
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE refresh_tokens (
  id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  family_id       UUID NOT NULL,
  token_hash      CHAR(64) NOT NULL,
  issued_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
  expires_at      TIMESTAMPTZ NOT NULL,
  revoked_at      TIMESTAMPTZ NULL,
  revoked_reason  TEXT NULL,
  replaced_by_id  UUID NULL REFERENCES refresh_tokens(id),
  user_agent      TEXT NULL,
  CONSTRAINT uq_refresh_token_hash UNIQUE (token_hash),
  CONSTRAINT ck_refresh_expiry  CHECK (expires_at > issued_at),
  CONSTRAINT ck_refresh_reason  CHECK (revoked_reason IS NULL OR revoked_reason IN
    ('ROTATED','LOGOUT','LOGOUT_ALL','REUSE_DETECTED','USER_DISABLED','PASSWORD_CHANGED')),
  CONSTRAINT ck_refresh_revoked CHECK ((revoked_at IS NULL) = (revoked_reason IS NULL)),
  CONSTRAINT ck_refresh_ua      CHECK (user_agent IS NULL OR char_length(user_agent) <= 255)
);
CREATE INDEX ix_refresh_user   ON refresh_tokens (user_id) WHERE revoked_at IS NULL;
CREATE INDEX ix_refresh_family ON refresh_tokens (family_id);
CREATE INDEX ix_refresh_expiry ON refresh_tokens (expires_at);
"""

DOWNGRADE_SQL = """
DROP TABLE IF EXISTS refresh_tokens;
DROP TABLE IF EXISTS profiles;
DROP TABLE IF EXISTS users;
"""


def upgrade() -> None:
    run_sql_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    run_sql_script(op.get_bind(), DOWNGRADE_SQL)
