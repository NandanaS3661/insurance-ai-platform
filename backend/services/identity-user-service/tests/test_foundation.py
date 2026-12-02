"""Foundation checks: health endpoints, route protection, migrations up/down/up."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from insurance_shared.common import route_auth_report
from insurance_shared.testing import alembic_downgrade, alembic_upgrade, temporary_database

SERVICE_DIR = Path(__file__).resolve().parents[1]


def test_live_and_ready(client: TestClient) -> None:
    live = client.get("/health/live")
    ready = client.get("/health/ready")
    assert live.status_code == 200 and live.json() == {"status": "ok", "service": "identity-service"}
    assert ready.status_code == 200, ready.json()
    assert ready.json()["checks"]["database"] == "ok"


def test_every_route_declares_authorization(app: FastAPI) -> None:
    assert route_auth_report(app) == []


async def test_migrations_upgrade_downgrade_upgrade() -> None:
    async with temporary_database("identity_mig") as (_, sync_url):
        alembic_upgrade(SERVICE_DIR, sync_url)
        alembic_downgrade(SERVICE_DIR, sync_url, "base")
        alembic_upgrade(SERVICE_DIR, sync_url)


def test_jwks_publishes_public_key_only(client: TestClient) -> None:
    body = client.get("/.well-known/jwks.json").json()
    (key,) = body["keys"]
    assert key["kty"] == "RSA" and key["alg"] == "RS256" and key["use"] == "sig"
    assert "d" not in key and "p" not in key  # no private components


def test_orm_matches_migrated_schema(database: tuple[str, str]) -> None:
    """The SQLAlchemy models must match the SDD DDL applied by the migrations (T-ID-12 companion)."""
    from app.models import Base
    from insurance_shared.testing import schema_drift

    assert schema_drift(Base.metadata, database[1]) == []


async def test_database_constraints(database: tuple[str, str]) -> None:  # T-ID-12
    import pytest
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(database[0])
    bad_rows = [
        "INSERT INTO users (email, password_hash, role) VALUES ('UPPER@example.test', 'h', 'CLIENT')",
        "INSERT INTO users (email, password_hash, role) VALUES ('x@example.test', 'h', 'SUPERUSER')",
        "INSERT INTO users (email, password_hash, role, status) VALUES ('y@example.test', 'h', 'CLIENT', 'GONE')",
        "INSERT INTO users (email, password_hash, role) VALUES ('no-at-sign', 'h', 'CLIENT')",
    ]
    try:
        for sql in bad_rows:
            async with engine.begin() as conn:
                with pytest.raises(IntegrityError):
                    await conn.execute(text(sql))
    finally:
        await engine.dispose()
