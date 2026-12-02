"""Service HTTP client: retries, error mapping, circuit breaker, headers (SDD §11.2)."""

from __future__ import annotations

import httpx
import pytest
import respx

from insurance_shared.common import ApiError, ServiceClient
from insurance_shared.logging.context import set_request_id
from insurance_shared.security import ServiceTokenProvider

BASE = "http://product:8000"


def client(**kw) -> ServiceClient:  # type: ignore[no-untyped-def]
    return ServiceClient("product-service", BASE, backoff_base_s=0.001, **kw)


@respx.mock
async def test_get_retries_then_succeeds_and_sends_request_id() -> None:
    set_request_id("6f1c2b9e-3d5a-4c7e-9a10-2b8f4e1d7c33")
    route = respx.get(f"{BASE}/x").mock(side_effect=[httpx.Response(503), httpx.Response(200, json={"ok": 1})])
    assert await client().get_json("/x") == {"ok": 1}
    assert route.call_count == 2
    assert route.calls[0].request.headers["x-request-id"] == "6f1c2b9e-3d5a-4c7e-9a10-2b8f4e1d7c33"


@respx.mock
async def test_post_without_idempotency_key_is_not_retried() -> None:
    route = respx.post(f"{BASE}/x").mock(return_value=httpx.Response(503))
    with pytest.raises(ApiError) as exc:
        await client().post_json("/x", {})
    assert exc.value.code == "DOWNSTREAM_UNAVAILABLE" and route.call_count == 1


@respx.mock
async def test_post_with_idempotency_key_is_retried_with_same_key() -> None:
    route = respx.post(f"{BASE}/x").mock(side_effect=[httpx.ConnectError("down"), httpx.Response(201, json={})])
    await client().post_json("/x", {}, idempotency_key="k-1")
    assert route.call_count == 2
    assert {c.request.headers["idempotency-key"] for c in route.calls} == {"k-1"}


@respx.mock
async def test_business_errors_pass_through_and_auth_errors_map_to_502() -> None:
    respx.post(f"{BASE}/a").mock(
        return_value=httpx.Response(
            409, json={"error": {"code": "AGENT_AT_CAPACITY", "message": "full", "details": []}}
        )
    )
    respx.get(f"{BASE}/b").mock(return_value=httpx.Response(403, json={"error": {"code": "FORBIDDEN"}}))
    with pytest.raises(ApiError) as passthrough:
        await client().post_json("/a", {})
    assert passthrough.value.status_code == 409 and passthrough.value.code == "AGENT_AT_CAPACITY"
    with pytest.raises(ApiError) as mapped:
        await client().get_json("/b")
    assert mapped.value.status_code == 502 and mapped.value.code == "DOWNSTREAM_ERROR"


@respx.mock
async def test_timeout_maps_to_504() -> None:
    respx.get(f"{BASE}/slow").mock(side_effect=httpx.ReadTimeout("slow"))
    with pytest.raises(ApiError) as exc:
        await client(retries=0).get_json("/slow")
    assert exc.value.status_code == 504 and exc.value.code == "DOWNSTREAM_TIMEOUT"


@respx.mock
async def test_circuit_breaker_opens_after_repeated_failures() -> None:
    route = respx.get(f"{BASE}/x").mock(side_effect=httpx.ConnectError("down"))
    c = client(retries=0)
    for _ in range(5):
        with pytest.raises(ApiError):
            await c.get_json("/x")
    calls = route.call_count
    with pytest.raises(ApiError) as exc:
        await c.get_json("/x")
    assert exc.value.code == "DOWNSTREAM_UNAVAILABLE" and route.call_count == calls  # short-circuited


@respx.mock
async def test_service_token_attached_and_cached() -> None:
    token_route = respx.post("http://identity:8000/internal/auth/service-token").mock(
        return_value=httpx.Response(200, json={"access_token": "svc-token", "expires_in": 300})
    )
    target = respx.get(f"{BASE}/internal/y").mock(return_value=httpx.Response(200, json={}))
    provider = ServiceTokenProvider(
        "http://identity:8000/internal/auth/service-token", "application-service", "s3cret", ["products.read"]
    )
    c = client(token_provider=provider)
    await c.get_json("/internal/y")
    await c.get_json("/internal/y")
    assert token_route.call_count == 1
    assert target.calls[0].request.headers["authorization"] == "Bearer svc-token"


@respx.mock
async def test_user_token_mode_forwards_callers_token() -> None:
    target = respx.get(f"{BASE}/api/v1/products").mock(return_value=httpx.Response(200, json={}))
    await client().get_json("/api/v1/products", user_token="user-jwt")
    assert target.calls[0].request.headers["authorization"] == "Bearer user-jwt"
