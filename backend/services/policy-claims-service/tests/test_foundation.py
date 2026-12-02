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
    assert live.status_code == 200 and live.json() == {"status": "ok", "service": "policy-claims-service"}
    assert ready.status_code == 200, ready.json()
    assert ready.json()["checks"]["database"] == "ok"


def test_every_route_declares_authorization(app: FastAPI) -> None:
    assert route_auth_report(app) == []


async def test_migrations_upgrade_downgrade_upgrade() -> None:
    async with temporary_database("policy_claims_mig") as (_, sync_url):
        alembic_upgrade(SERVICE_DIR, sync_url)
        alembic_downgrade(SERVICE_DIR, sync_url, "base")
        alembic_upgrade(SERVICE_DIR, sync_url)
