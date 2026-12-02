"""Standard error format, request ids, health endpoints and the 'every route protected' check."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

from insurance_shared.common import ApiError, ServiceSettings, create_service_app, route_auth_report
from insurance_shared.common.db import Database
from insurance_shared.security import require_roles
from insurance_shared.security.jwt import JwtVerifier


class Body(BaseModel):
    name: str = Field(min_length=2)


def _app(protected: bool = True) -> FastAPI:
    router = APIRouter()

    deps = [Depends(require_roles("ADMIN"))] if protected else []

    @router.post("/things", dependencies=deps)
    async def create(body: Body) -> dict[str, str]:
        return {"name": body.name}

    @router.get("/boom", dependencies=deps)
    async def boom() -> None:
        raise RuntimeError("secret internal detail")

    @router.get("/conflict", dependencies=deps)
    async def conflict() -> None:
        raise ApiError(409, "VERSION_CONFLICT", "Record changed.", [{"field": "version", "issue": "stale"}])

    settings = ServiceSettings(service_name="test-svc", database_url="postgresql+asyncpg://x@/nowhere?host=/nope")
    return create_service_app(
        settings,
        title="test",
        routers=[router],
        jwt_verifier=JwtVerifier("identity-service", "insurance-platform"),
        database=Database("postgresql+asyncpg://x@/nowhere?host=/nonexistent-socket-dir"),
    )


def test_validation_error_uses_standard_shape(keys) -> None:  # type: ignore[no-untyped-def]
    app = _app()
    with TestClient(app) as client:
        app.state.jwt_verifier.set_static_jwks(keys.jwks)
        token = keys.token("0b6f6c8e-1f1a-4c1e-9f55-1c2a3b4c5d01", "ADMIN")
        resp = client.post("/things", json={"name": "x"}, headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 422
    body = resp.json()["error"]
    assert body["code"] == "VALIDATION_FAILED"
    assert body["details"][0]["field"] == "name"
    assert body["request_id"] == resp.headers["x-request-id"]


def test_request_id_is_propagated_when_valid() -> None:
    rid = "6f1c2b9e-3d5a-4c7e-9a10-2b8f4e1d7c33"
    with TestClient(_app()) as client:
        resp = client.get("/health/live", headers={"X-Request-ID": rid})
        bad = client.get("/health/live", headers={"X-Request-ID": "not-a-uuid"})
    assert resp.headers["x-request-id"] == rid
    UUID(bad.headers["x-request-id"])  # replaced by a generated uuid


def test_unauthenticated_and_forbidden(keys) -> None:  # type: ignore[no-untyped-def]
    app = _app()
    with TestClient(app) as client:
        app.state.jwt_verifier.set_static_jwks(keys.jwks)
        anon = client.post("/things", json={"name": "ok"})
        client_token = keys.token("0b6f6c8e-1f1a-4c1e-9f55-1c2a3b4c5d03", "CLIENT")
        denied = client.post("/things", json={"name": "ok"}, headers={"Authorization": f"Bearer {client_token}"})
    assert anon.status_code == 401 and anon.json()["error"]["code"] == "UNAUTHENTICATED"
    assert denied.status_code == 403 and denied.json()["error"]["code"] == "FORBIDDEN"


def test_unhandled_error_hides_details(keys) -> None:  # type: ignore[no-untyped-def]
    app = _app()
    with TestClient(app, raise_server_exceptions=False) as client:
        app.state.jwt_verifier.set_static_jwks(keys.jwks)
        token = keys.token("0b6f6c8e-1f1a-4c1e-9f55-1c2a3b4c5d01", "ADMIN")
        resp = client.get("/boom", headers={"Authorization": f"Bearer {token}"})
        conflict = client.get("/conflict", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 500
    assert resp.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "secret" not in resp.text
    assert conflict.status_code == 409 and conflict.json()["error"]["details"][0]["field"] == "version"


def test_unknown_route_is_standard_404() -> None:
    with TestClient(_app()) as client:
        resp = client.get("/nope")
    assert resp.status_code == 404 and resp.json()["error"]["code"] == "NOT_FOUND"


def test_readiness_reports_database_failure() -> None:
    with TestClient(_app()) as client:
        live = client.get("/health/live")
        ready = client.get("/health/ready")
    assert live.status_code == 200 and live.json()["service"] == "test-svc"
    assert ready.status_code == 503
    assert ready.json()["checks"]["database"].startswith("failed")


def test_route_auth_report_flags_unprotected_routes() -> None:
    assert route_auth_report(_app(protected=True)) == []
    missing = route_auth_report(_app(protected=False))
    assert {m["path"] for m in missing} == {"/things", "/boom", "/conflict"}
