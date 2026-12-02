"""Test fixtures: a fresh migrated database per test session and an app wired to test JWT keys."""

from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from insurance_shared.testing import TestKeys, alembic_upgrade, make_test_keys, temporary_database

SERVICE_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def keys() -> TestKeys:
    return make_test_keys()


@pytest.fixture(scope="session")
async def database() -> AsyncIterator[tuple[str, str]]:
    async with temporary_database("policy_claims_test") as urls:
        alembic_upgrade(SERVICE_DIR, urls[1])
        yield urls


@pytest.fixture(scope="session")
def settings(database: tuple[str, str]) -> Settings:
    return Settings(database_url=database[0], jwks_url=None)  # type: ignore[call-arg]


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
