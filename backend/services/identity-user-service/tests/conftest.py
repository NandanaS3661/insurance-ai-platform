"""Test fixtures: a fresh migrated database, seeded synthetic users, and helpers to log in as each role."""

import asyncio
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.seed import seed
from insurance_shared.testing import TestKeys, alembic_upgrade, make_test_keys, temporary_database

SERVICE_DIR = Path(__file__).resolve().parents[1]
DEMO_PASSWORD = "Demo!Passw0rd-2026"
ADMIN = "admin.demo@example.test"
AGENT = "agent.priya@example.test"
CLIENT = "client.arjun@example.test"


@pytest.fixture(scope="session")
def keys() -> TestKeys:
    return make_test_keys()


@pytest.fixture(scope="session")
async def database() -> AsyncIterator[tuple[str, str]]:
    async with temporary_database("identity_test") as urls:
        alembic_upgrade(SERVICE_DIR, urls[1])
        yield urls


@pytest.fixture(scope="session")
def settings(database: tuple[str, str], keys: TestKeys, tmp_path_factory: pytest.TempPathFactory) -> Settings:
    key_file = tmp_path_factory.mktemp("keys") / "jwt_private_key.pem"
    key_file.write_bytes(keys.private_pem)
    settings = Settings(
        database_url=database[0],
        jwks_url=None,
        jwt_private_key_file=str(key_file),
        jwt_key_id=keys.kid,
        ip_hash_secret="test-ip-secret",
        agent_service_client_secret="agent-secret",
        application_service_client_secret="application-secret",
        policy_claims_service_client_secret="policy-secret",
        registrations_per_ip_per_hour=1000,
    )
    asyncio.run(seed(settings, DEMO_PASSWORD))
    return settings


@pytest.fixture
def make_app(settings: Settings) -> Callable[..., FastAPI]:
    def factory(**overrides: Any) -> FastAPI:
        return create_app(settings.model_copy(update=overrides))

    return factory


@pytest.fixture
def app(make_app: Callable[..., FastAPI]) -> FastAPI:
    return make_app()


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    # https base URL so the Secure refresh cookie is stored and sent like in a browser
    with TestClient(app, base_url="https://testserver") as c:
        yield c


@pytest.fixture
def login(client: TestClient) -> Callable[[str, str], dict[str, str]]:
    def do(email: str, password: str = DEMO_PASSWORD) -> dict[str, str]:
        resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
        assert resp.status_code == 200, resp.text
        return {"Authorization": f"Bearer {resp.json()['access_token']}"}

    return do


@pytest.fixture
def admin(login: Callable[[str, str], dict[str, str]]) -> dict[str, str]:
    return login(ADMIN, DEMO_PASSWORD)


def unique_email(prefix: str = "user") -> str:
    return f"{prefix}.{uuid4().hex[:10]}@example.test"


def idem() -> dict[str, str]:
    return {"Idempotency-Key": str(uuid4())}
