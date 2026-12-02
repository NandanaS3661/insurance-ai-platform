"""SQLAlchemy definitions and migration DDL for the shared technical tables (SDD §1.5.5, DC-02).

The DDL strings are the SDD's executable statements; services run them from their first Alembic migration
so every database has identical technical tables.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import (
    CHAR,
    TIMESTAMP,
    Column,
    Integer,
    MetaData,
    Table,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID


def define_technical_tables(metadata: MetaData) -> tuple[Table, Table, Table]:
    audit = Table(
        "audit_events",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")),
        Column("occurred_at", TIMESTAMP(timezone=True), nullable=False, server_default=text("now()")),
        Column("actor_id", UUID(as_uuid=True)),
        Column("actor_role", Text, nullable=False),
        Column("action", Text, nullable=False),
        Column("entity_type", Text, nullable=False),
        Column("entity_id", UUID(as_uuid=True)),
        Column("request_id", UUID(as_uuid=True)),
        Column("outcome", Text, nullable=False, server_default=text("'SUCCESS'")),
        Column("metadata", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    )
    idem = Table(
        "idempotency_keys",
        metadata,
        Column("idempotency_key", UUID(as_uuid=True), primary_key=True),
        Column("caller_id", Text, primary_key=True),
        Column("endpoint", Text, primary_key=True),
        Column("request_hash", CHAR(64), nullable=False),
        Column("response_status", Integer),
        Column("response_body", JSONB),
        Column("created_at", TIMESTAMP(timezone=True), nullable=False, server_default=text("now()")),
        Column(
            "expires_at", TIMESTAMP(timezone=True), nullable=False, server_default=text("now() + interval '24 hours'")
        ),
    )
    outbox = Table(
        "outbox_events",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")),
        Column("event_type", Text, nullable=False),
        Column("aggregate_type", Text, nullable=False),
        Column("aggregate_id", UUID(as_uuid=True), nullable=False),
        Column("payload", JSONB, nullable=False),
        Column("occurred_at", TIMESTAMP(timezone=True), nullable=False, server_default=text("now()")),
        Column("status", Text, nullable=False, server_default=text("'PENDING'")),
        Column("attempts", Integer, nullable=False, server_default=text("0")),
        Column("next_attempt_at", TIMESTAMP(timezone=True), nullable=False, server_default=text("now()")),
        Column("last_error", Text),
        Column("delivered_at", TIMESTAMP(timezone=True)),
    )
    return audit, idem, outbox


# Executable DDL — verbatim from SDD §1.5.5 (used by each service's first migration).
BASE_DDL = r"""
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger AS $$
BEGIN
  NEW.updated_at := now();
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TABLE audit_events (
  id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  occurred_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
  actor_id      UUID NULL,
  actor_role    TEXT NOT NULL,
  action        TEXT NOT NULL,
  entity_type   TEXT NOT NULL,
  entity_id     UUID NULL,
  request_id    UUID NULL,
  outcome       TEXT NOT NULL DEFAULT 'SUCCESS',
  metadata      JSONB NOT NULL DEFAULT '{}'::jsonb,
  CONSTRAINT ck_audit_actor_role CHECK (actor_role IN ('CLIENT','AGENT','ADMIN','SERVICE','SYSTEM','ANONYMOUS')),
  CONSTRAINT ck_audit_outcome    CHECK (outcome IN ('SUCCESS','DENIED','FAILED'))
);
CREATE INDEX ix_audit_entity   ON audit_events (entity_type, entity_id, occurred_at DESC);
CREATE INDEX ix_audit_actor    ON audit_events (actor_id, occurred_at DESC);
CREATE INDEX ix_audit_occurred ON audit_events (occurred_at DESC);

CREATE TABLE idempotency_keys (
  idempotency_key UUID NOT NULL,
  caller_id       TEXT NOT NULL,
  endpoint        TEXT NOT NULL,
  request_hash    CHAR(64) NOT NULL,
  response_status INTEGER NULL,
  response_body   JSONB NULL,
  created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
  expires_at      TIMESTAMPTZ NOT NULL DEFAULT now() + INTERVAL '24 hours',
  CONSTRAINT pk_idempotency_keys PRIMARY KEY (idempotency_key, caller_id, endpoint)
);
CREATE INDEX ix_idem_expires ON idempotency_keys (expires_at);

CREATE TABLE outbox_events (
  id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  event_type      TEXT NOT NULL,
  aggregate_type  TEXT NOT NULL,
  aggregate_id    UUID NOT NULL,
  payload         JSONB NOT NULL,
  occurred_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
  status          TEXT NOT NULL DEFAULT 'PENDING',
  attempts        INTEGER NOT NULL DEFAULT 0,
  next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  last_error      TEXT NULL,
  delivered_at    TIMESTAMPTZ NULL,
  CONSTRAINT ck_outbox_status CHECK (status IN ('PENDING','DELIVERED','FAILED'))
);
CREATE INDEX ix_outbox_pending ON outbox_events (status, next_attempt_at) WHERE status = 'PENDING';
"""

BASE_DOWNGRADE_DDL = """
DROP TABLE IF EXISTS outbox_events;
DROP TABLE IF EXISTS idempotency_keys;
DROP TABLE IF EXISTS audit_events;
DROP FUNCTION IF EXISTS set_updated_at();
"""


def append_only_sql(table: str) -> str:
    """Revoke UPDATE/DELETE on ``table`` from this database's ``<svc>_app`` role (SDD §12.9).

    The app role name is derived from the database name (``identity_db`` → ``identity_app``) and the
    statement is skipped when the role does not exist (e.g. in a developer's throwaway database).
    """
    sql = f"""
DO $$
DECLARE app_role TEXT := regexp_replace(current_database(), '_db$', '') || '_app';
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = app_role) THEN
    EXECUTE format('REVOKE UPDATE, DELETE, TRUNCATE ON TABLE {table} FROM %I', app_role);
  END IF;
END $$;
"""  # noqa: S608 - table name is an internal constant, not user input
    return sql


# Module-level table objects used by the shared helpers (audit, idempotency, outbox).
TECHNICAL_METADATA = MetaData()
AUDIT_EVENTS, IDEMPOTENCY_KEYS, OUTBOX_EVENTS = define_technical_tables(TECHNICAL_METADATA)


def run_sql_script(bind: Any, sql: str) -> None:
    """Execute a multi-statement SQL script inside an Alembic migration.

    Uses the raw psycopg connection without parameters so that ``%`` (e.g. ``format('%I', ...)``) and ``$$``
    bodies are sent verbatim; the statements still run inside Alembic's transaction.
    """
    bind.connection.driver_connection.execute(sql)
