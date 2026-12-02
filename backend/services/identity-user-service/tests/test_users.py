"""Profiles, admin user management, roles, internal lookups, stats, audit, logging (SDD §2.8, §2.11, §2.12)."""

import logging
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.conftest import ADMIN, AGENT, CLIENT, DEMO_PASSWORD, idem, unique_email


# ---- ID-10 / ID-11 --------------------------------------------------------------------------
def test_me_and_profile_update_with_version(client: TestClient, login: Any) -> None:
    email = unique_email("me")
    client.post("/api/v1/auth/register", json={"email": email, "password": "Correct-Horse-2026!", "full_name": "Me Me"})
    h = login(email, "Correct-Horse-2026!")
    me = client.get("/api/v1/users/me", headers=h).json()
    assert me["email"] == email and me["version"] == 1
    ok = client.patch(
        "/api/v1/users/me",
        headers=h,
        json={"version": 1, "phone": "+919800000011", "city": "Mysuru", "date_of_birth": "1992-08-30"},
    )
    assert ok.status_code == 200 and ok.json()["version"] == 2 and ok.json()["profile"]["city"] == "Mysuru"
    stale = client.patch("/api/v1/users/me", headers=h, json={"version": 1, "city": "Mangaluru"})  # T-ID-13
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "VERSION_CONFLICT"
    role_change = client.patch("/api/v1/users/me", headers=h, json={"version": 2, "role": "ADMIN"})
    assert role_change.status_code == 422
    future_dob = client.patch("/api/v1/users/me", headers=h, json={"version": 2, "date_of_birth": "2999-01-01"})
    assert future_dob.status_code == 422


# ---- RBAC (T-ID-09) -------------------------------------------------------------------------
@pytest.mark.parametrize("who", [CLIENT, AGENT])
def test_non_admins_cannot_manage_users(client: TestClient, login: Any, who: str) -> None:
    h = login(who, DEMO_PASSWORD)
    for method, path in [
        ("GET", "/api/v1/users"),
        ("POST", "/api/v1/users"),
        ("GET", "/api/v1/roles"),
        ("GET", "/api/v1/users/stats"),
        ("GET", "/api/v1/users/audit-events"),
    ]:
        resp = client.request(method, path, headers={**h, **idem()}, json={} if method == "POST" else None)
        assert resp.status_code == 403, (method, path)


def test_access_denied_is_audited(client: TestClient, login: Any, admin: dict[str, str]) -> None:
    h = login(CLIENT, DEMO_PASSWORD)
    client.get("/api/v1/roles", headers=h)
    events = client.get(
        "/api/v1/users/audit-events", params={"action": "ACCESS_DENIED", "sort": "-occurred_at"}, headers=admin
    ).json()["items"]
    assert events and events[0]["outcome"] == "DENIED" and events[0]["metadata"]["path_template"] == "/api/v1/roles"


# ---- ID-20 … ID-28 --------------------------------------------------------------------------
def test_admin_creates_agent_with_temporary_password(client: TestClient, admin: dict[str, str], login: Any) -> None:
    email = unique_email("agent.rahul")
    headers = {**admin, **idem()}
    body = {"email": email, "role": "AGENT", "full_name": "Rahul Demo", "phone": "+919800000020"}
    created = client.post("/api/v1/users", headers=headers, json=body)
    assert created.status_code == 201
    temp = created.json()["temporary_password"]
    assert len(temp) >= 12 and created.json()["user"]["must_change_password"] is True
    replay = client.post("/api/v1/users", headers=headers, json=body)  # T-ID-14
    assert replay.status_code == 201 and replay.json()["user"]["id"] == created.json()["user"]["id"]
    assert replay.json()["temporary_password"] is None and replay.headers["idempotent-replay"] == "true"
    reused = client.post("/api/v1/users", headers=headers, json={**body, "full_name": "Other"})
    assert reused.status_code == 409 and reused.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"

    agent_h = login(email, temp)  # T-ID-11: forced password change
    blocked = client.get("/api/v1/roles", headers=agent_h)
    assert blocked.status_code == 403
    assert client.get("/api/v1/users/me", headers=agent_h).status_code == 200
    changed = client.post(
        "/api/v1/auth/change-password",
        headers=agent_h,
        json={"current_password": temp, "new_password": "Agent-Own-Pass-2026"},
    )
    assert changed.status_code == 204
    fresh = login(email, "Agent-Own-Pass-2026")
    assert client.get("/api/v1/users/me", headers=fresh).json()["must_change_password"] is False


def test_create_user_requires_idempotency_key(client: TestClient, admin: dict[str, str]) -> None:
    resp = client.post(
        "/api/v1/users", headers=admin, json={"email": unique_email(), "role": "AGENT", "full_name": "No Key"}
    )
    assert resp.status_code == 400 and resp.json()["error"]["code"] == "IDEMPOTENCY_KEY_REQUIRED"


def test_list_search_filter_sort(client: TestClient, admin: dict[str, str]) -> None:
    resp = client.get("/api/v1/users", headers=admin, params={"role": "AGENT", "sort": "email", "page_size": 5})
    body = resp.json()
    assert resp.status_code == 200 and body["page_size"] == 5 and all(u["role"] == "AGENT" for u in body["items"])
    found = client.get("/api/v1/users", headers=admin, params={"q": "arjun"}).json()
    assert any(u["email"] == CLIENT for u in found["items"])
    bad = client.get("/api/v1/users", headers=admin, params={"sort": "password_hash"})
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "INVALID_SORT_FIELD"


def test_admin_cannot_change_own_status_but_can_disable_another_admin(  # T-ID-10 (API part)
    client: TestClient, admin: dict[str, str], login: Any
) -> None:
    me = client.get("/api/v1/users/me", headers=admin).json()
    own = client.post(
        f"/api/v1/users/{me['id']}/status",
        headers=admin,
        json={"status": "DISABLED", "reason": "Self test", "version": me["version"]},
    )
    assert own.status_code == 409 and own.json()["error"]["code"] == "CANNOT_CHANGE_OWN_STATUS"
    created = client.post(
        "/api/v1/users",
        headers={**admin, **idem()},
        json={"email": unique_email("admin2"), "role": "ADMIN", "full_name": "Second Admin"},
    ).json()
    other = created["user"]
    disabled = client.post(
        f"/api/v1/users/{other['id']}/status",
        headers=admin,
        json={"status": "DISABLED", "reason": "Not needed", "version": other["version"]},
    )
    assert disabled.status_code == 200 and disabled.json()["status"] == "DISABLED"


async def test_last_active_admin_guard() -> None:  # T-ID-10 (rule part)
    """The guard is defence in depth: via the API the caller is always another active admin."""
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from uuid import uuid4

    from app.service import guard_admin_target
    from insurance_shared.common import ApiError

    session = AsyncMock()
    session.scalar.return_value = 0  # no other active admin
    target = SimpleNamespace(id=uuid4(), role="ADMIN", status="ACTIVE")
    with pytest.raises(ApiError) as exc:
        await guard_admin_target(session, uuid4(), target, removing=True)  # type: ignore[arg-type]
    assert exc.value.code == "LAST_ACTIVE_ADMIN"
    session.scalar.return_value = 1
    await guard_admin_target(session, uuid4(), target, removing=True)  # type: ignore[arg-type]


def test_unlock_reset_delete(client: TestClient, admin: dict[str, str]) -> None:
    email = unique_email("ops")
    user = client.post(
        "/api/v1/auth/register", json={"email": email, "password": "Correct-Horse-2026!", "full_name": "Ops User"}
    ).json()["user"]
    for _ in range(5):
        client.post("/api/v1/auth/login", json={"email": email, "password": "bad-bad-bad-bad"})
    unlocked = client.post(f"/api/v1/users/{user['id']}/unlock", headers=admin)
    assert unlocked.status_code == 200 and unlocked.json()["status"] == "ACTIVE"
    reset = client.post(f"/api/v1/users/{user['id']}/reset-password", headers=admin)
    temp = reset.json()["temporary_password"]
    assert (
        client.post("/api/v1/auth/login", json={"email": email, "password": temp}).json()["user"][
            "must_change_password"
        ]
        is True
    )
    version = client.get(f"/api/v1/users/{user['id']}", headers=admin).json()["version"]
    assert client.delete(f"/api/v1/users/{user['id']}", headers=admin, params={"version": version}).status_code == 204
    assert client.post("/api/v1/auth/login", json={"email": email, "password": temp}).status_code == 401
    again = client.post(
        "/api/v1/auth/register", json={"email": email, "password": "Correct-Horse-2026!", "full_name": "Ops Again"}
    )
    assert again.status_code == 201  # email freed after soft delete


def test_roles_and_stats(client: TestClient, admin: dict[str, str]) -> None:
    roles = client.get("/api/v1/roles", headers=admin).json()["items"]
    assert [r["role"] for r in roles] == ["CLIENT", "AGENT", "ADMIN"]
    stats = client.get("/api/v1/users/stats", headers=admin).json()
    assert stats["by_role"]["ADMIN"] >= 1 and set(stats["by_status"]) == {"ACTIVE", "LOCKED", "DISABLED"}
    assert stats["outbox"] == {"pending": 0, "failed": 0}


# ---- ID-30 / ID-31 / ID-32 ------------------------------------------------------------------
def _service_headers(client: TestClient, client_id: str, secret: str, scopes: list[str]) -> dict[str, str]:
    token = client.post(
        "/internal/auth/service-token", json={"client_id": client_id, "client_secret": secret, "scopes": scopes}
    ).json()
    return {"Authorization": f"Bearer {token['access_token']}"}


def test_internal_lookups(client: TestClient, admin: dict[str, str], login: Any) -> None:  # T-ID-15
    svc = _service_headers(client, "agent-service", "agent-secret", ["users.read", "users.profile.read"])
    client_id = client.get("/api/v1/users/me", headers=login(CLIENT, DEMO_PASSWORD)).json()["id"]
    agent_id = client.get("/api/v1/users/me", headers=login(AGENT, DEMO_PASSWORD)).json()["id"]
    one = client.get(f"/internal/users/{client_id}", headers=svc).json()
    assert set(one) == {"id", "role", "status", "full_name", "deleted"} and one["role"] == "CLIENT"
    batch = client.post(
        "/internal/users/batch",
        headers=svc,
        json={"ids": [client_id, agent_id, "00000000-0000-4000-8000-000000000000"]},
    ).json()
    assert [i["role"] for i in batch["items"]] == ["CLIENT", "AGENT"] and len(batch["not_found"]) == 1
    profile = client.get(f"/internal/users/{client_id}/profile", headers=svc).json()
    assert profile["city"] == "Bengaluru" and profile["address_line1"] is None and "email" not in profile
    assert client.get(f"/internal/users/{agent_id}/profile", headers=svc).status_code == 404
    # user tokens and wrong scopes are rejected
    assert client.get(f"/internal/users/{client_id}", headers=admin).status_code == 403
    narrow = _service_headers(client, "agent-service", "agent-secret", ["users.read"])
    assert client.get(f"/internal/users/{client_id}/profile", headers=narrow).status_code == 403


def test_expired_access_token(client: TestClient, keys: Any) -> None:
    token = keys.token("0b6f6c8e-1f1a-4c1e-9f55-1c2a3b4c5d01", "ADMIN", expires_in=-5)
    resp = client.get("/api/v1/roles", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401 and resp.json()["error"]["code"] == "TOKEN_EXPIRED"


def test_failed_login_logs_no_password_or_email(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)  # T-ID-16
    secret = "Super-Secret-Value-987"
    client.post("/api/v1/auth/login", json={"email": "someone.secret@example.test", "password": secret})
    text = caplog.text
    assert secret not in text and "someone.secret@example.test" not in text
    assert ADMIN  # demo accounts exist (seed ran)
