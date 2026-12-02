"""Fixtures for the shared package tests.

Database tests need PostgreSQL 16. ``TEST_PG_ADMIN_URL`` (superuser, asyncpg URL) selects the server; the Makefile
sets it from .env for the PostgreSQL published by docker compose on localhost:5432.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from insurance_shared.common.db import execute_script
from insurance_shared.common.technical_tables import BASE_DDL
from insurance_shared.testing import TestKeys, make_test_keys, temporary_database


@pytest.fixture(scope="session")
def keys() -> TestKeys:
    return make_test_keys()


@pytest.fixture(scope="session")
async def pg_engine() -> AsyncIterator[AsyncEngine]:
    """A fresh database with the base technical tables, dropped at the end of the session."""
    async with temporary_database("shared_test") as (async_url, _):
        engine = create_async_engine(async_url)
        async with engine.begin() as conn:
            await execute_script(conn, BASE_DDL)
        yield engine
        await engine.dispose()


@pytest.fixture
def sessionmaker(pg_engine: AsyncEngine) -> async_sessionmaker:  # type: ignore[type-arg]
    return async_sessionmaker(pg_engine, expire_on_commit=False)
