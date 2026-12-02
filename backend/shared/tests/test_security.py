"""JWT verification and authorization dependencies (SDD §12.1-§12.3, T-ID-08)."""

from __future__ import annotations

import time

import jwt
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from insurance_shared.common.errors import ApiError, install_error_handlers
from insurance_shared.security import JwtVerifier, Principal, require_roles, require_scope
from insurance_shared.testing import make_test_keys

USER = "0b6f6c8e-1f1a-4c1e-9f55-1c2a3b4c5d03"


def verifier(keys) -> JwtVerifier:  # type: ignore[no-untyped-def]
    return JwtVerifier("identity-service", "insurance-platform", static_jwks=keys.jwks)


async def test_valid_access_token(keys) -> None:  # type: ignore[no-untyped-def]
    p = await verifier(keys).verify(keys.token(USER, "CLIENT"))
    assert p.role == "CLIENT" and str(p.user_id) == USER and not p.is_service


async def test_expired_token(keys) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ApiError) as exc:
        await verifier(keys).verify(keys.token(USER, "CLIENT", expires_in=-10))
    assert exc.value.status_code == 401 and exc.value.code == "TOKEN_EXPIRED"


@pytest.mark.parametrize(
    "mutate",
    [
        {"audience": "someone-else"},
        {"issuer": "evil"},
        {"typ": "refresh"},
    ],
)
async def test_wrong_claims_rejected(keys, mutate) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ApiError) as exc:
        await verifier(keys).verify(keys.token(USER, "CLIENT", **mutate))
    assert exc.value.status_code == 401


async def test_unknown_role_rejected(keys) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ApiError):
        await verifier(keys).verify(keys.token(USER, "SUPERUSER"))


async def test_alg_none_and_hs256_rejected(keys) -> None:  # type: ignore[no-untyped-def]
    now = int(time.time())
    claims = {
        "iss": "identity-service",
        "aud": "insurance-platform",
        "sub": USER,
        "role": "ADMIN",
        "iat": now,
        "exp": now + 60,
        "typ": "access",
    }
    none_token = jwt.encode(claims, None, algorithm="none", headers={"kid": keys.kid})  # type: ignore[arg-type]
    hs_token = jwt.encode(
        claims, "a-guessable-secret-that-is-long-enough-32b", algorithm="HS256", headers={"kid": keys.kid}
    )
    for token in (none_token, hs_token):
        with pytest.raises(ApiError) as exc:
            await verifier(keys).verify(token)
        assert exc.value.status_code == 401


async def test_signature_from_other_key_rejected(keys) -> None:  # type: ignore[no-untyped-def]
    other = make_test_keys(kid=keys.kid)  # same kid, different key
    with pytest.raises(ApiError):
        await verifier(keys).verify(other.token(USER, "ADMIN"))


async def test_service_token_scopes(keys) -> None:  # type: ignore[no-untyped-def]
    p = await verifier(keys).verify(
        keys.token("application-service", "SERVICE", scope="products.read assignments.check")
    )
    assert p.is_service and p.scopes == frozenset({"products.read", "assignments.check"})


def _app(keys) -> FastAPI:  # type: ignore[no-untyped-def]
    app = FastAPI()
    install_error_handlers(app)
    app.state.jwt_verifier = verifier(keys)

    @app.get("/admin")
    async def admin(p: Principal = Depends(require_roles("ADMIN"))) -> dict[str, str]:
        return {"sub": p.sub}

    @app.post("/password")
    async def password(p: Principal = Depends(require_roles("CLIENT", allow_password_change=True))) -> dict[str, str]:
        return {"ok": "yes"}

    @app.get("/client")
    async def client_only(p: Principal = Depends(require_roles("CLIENT"))) -> dict[str, str]:
        return {"ok": "yes"}

    @app.get("/internal/x")
    async def internal(p: Principal = Depends(require_scope("products.read"))) -> dict[str, str]:
        return {"svc": p.sub}

    return app


def test_role_and_scope_dependencies(keys) -> None:  # type: ignore[no-untyped-def]
    c = TestClient(_app(keys))
    h = lambda t: {"Authorization": f"Bearer {t}"}  # noqa: E731
    assert c.get("/admin", headers=h(keys.token(USER, "ADMIN"))).status_code == 200
    assert c.get("/admin", headers=h(keys.token(USER, "AGENT"))).status_code == 403
    # a service token never satisfies an end-user role check
    assert c.get("/admin", headers=h(keys.token("svc", "SERVICE", scope="products.read"))).status_code in (401, 403)
    assert c.get("/internal/x", headers=h(keys.token("svc", "SERVICE", scope="products.read"))).status_code == 200
    assert c.get("/internal/x", headers=h(keys.token("svc", "SERVICE", scope="other"))).status_code == 403
    assert c.get("/internal/x", headers=h(keys.token(USER, "ADMIN"))).status_code == 403
    assert c.get("/admin", headers={"Authorization": "Basic abc"}).status_code == 401


def test_password_change_required_blocks_except_opted_in(keys) -> None:  # type: ignore[no-untyped-def]
    c = TestClient(_app(keys))
    token = keys.token(USER, "CLIENT", extra={"pwd_change": True})
    blocked = c.get("/client", headers={"Authorization": f"Bearer {token}"})
    assert blocked.status_code == 403 and blocked.json()["error"]["code"] == "PASSWORD_CHANGE_REQUIRED"
    assert c.post("/password", headers={"Authorization": f"Bearer {token}"}).status_code == 200
