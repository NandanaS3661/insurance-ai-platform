"""Test fixtures: a fresh migrated and seeded database, an app wired to test JWT keys, and token helpers."""

import asyncio
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.seed import ADMIN_ID, CLIENT_ID, seed
from insurance_shared.testing import TestKeys, alembic_upgrade, make_test_keys, temporary_database

SERVICE_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def keys() -> TestKeys:
    return make_test_keys()


@pytest.fixture(scope="session")
async def database() -> AsyncIterator[tuple[str, str]]:
    async with temporary_database("product_test") as urls:
        alembic_upgrade(SERVICE_DIR, urls[1])
        yield urls


@pytest.fixture(scope="session")
def settings(database: tuple[str, str]) -> Settings:
    settings = Settings(database_url=database[0], jwks_url=None)  # type: ignore[call-arg]
    asyncio.run(seed(settings))
    return settings


@pytest.fixture
def app(settings: Settings, keys: TestKeys) -> FastAPI:
    application = create_app(settings)
    application.state.test_keys = keys
    return application


@pytest.fixture
def client(app: FastAPI, keys: TestKeys) -> Iterator[TestClient]:
    with TestClient(app) as c:
        app.state.jwt_verifier.set_static_jwks(keys.jwks)
        yield c


AGENT_ID = "0b6f6c8e-1f1a-4c1e-9f55-1c2a3b4c5d02"
USERS = {"ADMIN": str(ADMIN_ID), "AGENT": AGENT_ID, "CLIENT": str(CLIENT_ID)}


@pytest.fixture
def as_role(keys: TestKeys) -> Callable[..., dict[str, str]]:
    """Authorization headers for a demo user (or another ``sub``) with the given role."""

    def headers(role: str, sub: str | None = None) -> dict[str, str]:
        return {"Authorization": f"Bearer {keys.token(sub or USERS[role], role)}"}

    return headers


@pytest.fixture
def as_service(keys: TestKeys) -> Callable[..., dict[str, str]]:
    def headers(scope: str, client: str = "application-service") -> dict[str, str]:
        return {"Authorization": f"Bearer {keys.token(client, 'SERVICE', scope=scope)}"}

    return headers
