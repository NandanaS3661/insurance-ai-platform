"""Base settings shared by all services. Values come only from environment variables / .env files."""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class ServiceSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    service_name: str = Field(description="Service name used in logs, events and audit records")
    environment: str = "local"
    data_mode: str = "SYNTHETIC"
    log_level: str = "INFO"

    # Runtime connection (the <svc>_app role). Alembic uses MIGRATION_DATABASE_URL instead.
    database_url: str = Field(description="postgresql+asyncpg://<svc>_app:...@host:5432/<svc>_db")
    db_pool_size: int = 5

    # Token verification (SDD §12.1)
    jwt_issuer: str = "identity-service"
    jwt_audience: str = "insurance-platform"
    jwks_url: str | None = None  # e.g. http://identity-user-service:8000/.well-known/jwks.json

    # Service-to-service credentials (SDD §12.2); unset for services that call no one
    identity_internal_url: str | None = None
    service_client_id: str | None = None
    service_client_secret: str | None = None

    # Downstream defaults (SDD §11.2)
    http_timeout_s: float = 3.0
    http_retries: int = 2
