"""Test helpers shared by all services' test suites (not used at runtime)."""

from __future__ import annotations

import os
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine


@dataclass
class TestKeys:
    private_pem: bytes
    kid: str
    jwks: dict[str, Any]

    def token(
        self,
        sub: str,
        role: str,
        *,
        typ: str | None = None,
        scope: str | None = None,
        expires_in: int = 900,
        issuer: str = "identity-service",
        audience: str = "insurance-platform",
        extra: dict[str, Any] | None = None,
    ) -> str:
        now = int(time.time())
        claims: dict[str, Any] = {
            "iss": issuer,
            "aud": audience,
            "sub": sub,
            "role": role,
            "jti": str(uuid4()),
            "iat": now,
            "exp": now + expires_in,
            "typ": typ or ("service" if role == "SERVICE" else "access"),
        }
        if scope is not None:
            claims["scope"] = scope
        claims.update(extra or {})
        return jwt.encode(claims, self.private_pem, algorithm="RS256", headers={"kid": self.kid})


def make_test_keys(kid: str = "test-key") -> TestKeys:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    public_jwk: dict[str, Any] = RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
    public_jwk.update({"kid": kid, "use": "sig", "alg": "RS256"})
    return TestKeys(private_pem=pem, kid=kid, jwks={"keys": [public_jwk]})


# ---- database helpers for service test suites ------------------------------------------------


TEST_PG_ADMIN_URL = os.environ.get(
    "TEST_PG_ADMIN_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/postgres"
)


@asynccontextmanager
async def temporary_database(prefix: str) -> AsyncIterator[tuple[str, str]]:
    """Create an empty database and yield ``(async_url, sync_url)``; dropped afterwards."""
    name = f"{prefix}_{uuid.uuid4().hex[:8]}_db"
    admin = create_async_engine(TEST_PG_ADMIN_URL, isolation_level="AUTOCOMMIT")
    async with admin.connect() as conn:
        await conn.execute(text(f'CREATE DATABASE "{name}"'))
    base, _, query = TEST_PG_ADMIN_URL.partition("?")
    async_url = base.rsplit("/", 1)[0] + f"/{name}" + (f"?{query}" if query else "")
    sync_url = async_url.replace("+asyncpg", "+psycopg")
    try:
        yield async_url, sync_url
    finally:
        async with admin.connect() as conn:
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await admin.dispose()


def alembic_config(service_dir: Path, sync_url: str) -> object:
    from alembic.config import Config

    cfg = Config(str(service_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(service_dir / "migrations"))
    cfg.set_main_option("sqlalchemy.url", sync_url.replace("%", "%%"))
    return cfg


def alembic_upgrade(service_dir: Path, sync_url: str, revision: str = "head") -> None:
    from alembic import command

    command.upgrade(alembic_config(service_dir, sync_url), revision)  # type: ignore[arg-type]


def alembic_downgrade(service_dir: Path, sync_url: str, revision: str = "base") -> None:
    from alembic import command

    command.downgrade(alembic_config(service_dir, sync_url), revision)  # type: ignore[arg-type]


def schema_drift(metadata: Any, sync_url: str) -> list[str]:
    """Compare ORM tables/columns (name, nullability) with the migrated database; returns differences.

    Used by each service's tests so the SQLAlchemy models can never silently diverge from the SDD DDL.
    """
    from sqlalchemy import create_engine, inspect

    engine = create_engine(sync_url)
    problems: list[str] = []
    try:
        insp = inspect(engine)
        db_tables = set(insp.get_table_names())
        for table in metadata.sorted_tables:
            if table.name not in db_tables:
                problems.append(f"missing table {table.name}")
                continue
            db_cols = {c["name"]: c for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name not in db_cols:
                    problems.append(f"{table.name}.{col.name}: missing in database")
                elif bool(db_cols[col.name]["nullable"]) != bool(col.nullable):
                    problems.append(f"{table.name}.{col.name}: nullable mismatch")
            for name in db_cols:
                if name not in table.columns:
                    problems.append(f"{table.name}.{name}: not mapped in ORM")
    finally:
        engine.dispose()
    return problems
