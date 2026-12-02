"""Service wiring: health, schema drift, migrations up/down."""

from pathlib import Path

from fastapi.testclient import TestClient

from app.models import Base
from insurance_shared.testing import alembic_downgrade, alembic_upgrade, schema_drift, temporary_database

SERVICE_DIR = Path(__file__).resolve().parents[1]


def test_health(client: TestClient) -> None:
    assert client.get("/health/live").json()["status"] == "ok"
    ready = client.get("/health/ready")
    assert ready.status_code == 200, ready.text
    assert ready.json()["checks"]["embeddings"] == "ok"


def test_orm_matches_migrated_schema(database: tuple[str, str]) -> None:
    assert schema_drift(Base.metadata, database[1]) == []


async def test_migrations_downgrade_and_upgrade() -> None:
    async with temporary_database("knowledge_mig") as (_, sync_url):
        alembic_upgrade(SERVICE_DIR, sync_url)
        alembic_downgrade(SERVICE_DIR, sync_url, "base")
        alembic_upgrade(SERVICE_DIR, sync_url)
