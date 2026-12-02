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
    assert live.status_code == 200 and live.json() == {"status": "ok", "service": "product-service"}
    assert ready.status_code == 200, ready.json()
    assert ready.json()["checks"]["database"] == "ok"


def test_every_route_declares_authorization(app: FastAPI) -> None:
    assert route_auth_report(app) == []


async def test_migrations_upgrade_downgrade_upgrade() -> None:
    async with temporary_database("product_mig") as (_, sync_url):
        alembic_upgrade(SERVICE_DIR, sync_url)
        alembic_downgrade(SERVICE_DIR, sync_url, "base")
        alembic_upgrade(SERVICE_DIR, sync_url)


def test_orm_matches_migrated_schema(database: tuple[str, str]) -> None:
    from app.models import Base
    from insurance_shared.testing import schema_drift

    assert schema_drift(Base.metadata, database[1]) == []


def _sync(url: str) -> str:
    return url.replace("postgresql+psycopg", "postgresql")


def test_published_version_children_are_immutable(database: tuple[str, str]) -> None:  # T-PR-07
    import psycopg
    import pytest

    from app.seed import COVERAGE_ID, VERSION_ID

    with psycopg.connect(_sync(database[1])) as conn:
        with pytest.raises(psycopg.errors.CheckViolation, match="cannot be modified"):
            conn.execute(
                "INSERT INTO premium_rules (product_version_id, coverage_id, rule_type, amount, description) "
                "VALUES (%s, %s, 'FIXED_BASE', 1, 'sneaky rule')",
                (VERSION_ID, COVERAGE_ID),
            )
        conn.rollback()
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute("UPDATE coverages SET sum_insured_max = 2000000 WHERE id = %s", (COVERAGE_ID,))
        conn.rollback()
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute("DELETE FROM product_required_documents WHERE product_version_id = %s", (VERSION_ID,))


def test_one_published_version_per_product(database: tuple[str, str]) -> None:  # T-PR-08
    import psycopg
    import pytest

    from app.seed import ADMIN_ID, PRODUCT_ID

    with psycopg.connect(_sync(database[1])) as conn:
        with pytest.raises(psycopg.errors.UniqueViolation, match="uq_pv_one_published"):
            conn.execute(
                "INSERT INTO product_versions (product_id, version_no, status, term_months, published_at, "
                "published_by, created_by) VALUES (%s, 99, 'PUBLISHED', 12, now(), %s, %s)",
                (PRODUCT_ID, ADMIN_ID, ADMIN_ID),
            )


def test_quote_constraints(database: tuple[str, str]) -> None:
    import psycopg
    import pytest

    from app.seed import QUOTE_ID

    with psycopg.connect(_sync(database[1])) as conn:
        with pytest.raises(psycopg.errors.CheckViolation, match="ck_q_accepted"):
            conn.execute("UPDATE quotes SET status = 'ACCEPTED' WHERE id = %s", (QUOTE_ID,))
