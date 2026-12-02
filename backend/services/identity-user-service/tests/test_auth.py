"""Registration, login, lockout, refresh rotation, logout, password change, service tokens (SDD §2.8, §2.12)."""

import time
from typing import Any

import jwt
from fastapi.testclient import TestClient

from tests.conftest import CLIENT, DEMO_PASSWORD, unique_email

REFRESH_HEADERS = {"X-Requested-With": "insurance-web"}


def use_refresh_cookie(client: TestClient, value: str | None) -> None:
    """Replace the browser's refresh cookie (the jar stores the test host as ``testserver.local``)."""
    client.cookies.clear()
    if value:
        client.cookies.set("refresh_token", value, domain="testserver.local", path="/api/v1/auth")


def register(client: TestClient, email: str, password: str = "Correct-Horse-2026!", **extra: Any) -> Any:
    return client.post(
        "/api/v1/auth/register", json={"email": email, "password": password, "full_name": "Meera Sample", **extra}
    )


# ---- ID-01 ----------------------------------------------------------------------------------
def test_register_creates_client_with_argon2_hash(client: TestClient, admin: dict[str, str]) -> None:  # T-ID-01
    email = unique_email("meera")
    resp = register(client, email.upper(), phone="+919800000010")
    assert resp.status_code == 201, resp.text
    user = resp.json()["user"]
    assert user["role"] == "CLIENT" and user["email"] == email and user["status"] == "ACTIVE"
    detail = client.get(f"/api/v1/users/{user['id']}", headers=admin).json()
    assert detail["profile"]["phone"] == "+919800000010"
    audit = client.get("/api/v1/users/audit-events", params={"entity_id": user["id"]}, headers=admin).json()
    assert [e["action"] for e in audit["items"]] == ["USER_REGISTERED"]


def test_register_rejects_role_field(client: TestClient) -> None:  # T-ID-02
    resp = register(client, unique_email(), role="ADMIN")
    assert resp.status_code == 422 and resp.json()["error"]["details"][0]["field"] == "role"


def test_register_duplicate_email_any_case(client: TestClient) -> None:  # T-ID-03
    email = unique_email("dup")
    assert register(client, email).status_code == 201
    resp = register(client, email.upper())
    assert resp.status_code == 409 and resp.json()["error"]["code"] == "EMAIL_ALREADY_REGISTERED"


def test_register_password_policy(client: TestClient) -> None:
    short = register(client, unique_email(), password="short")
    assert short.status_code == 422 and "12 characters" in short.json()["error"]["details"][0]["issue"]
    email = unique_email("priyanka")
    contains_local = register(client, email, password=f"{email.split('@')[0]}-2026!!")
    assert contains_local.status_code == 422


def test_register_validation_errors(client: TestClient) -> None:
    resp = client.post(
        "/api/v1/auth/register", json={"email": "not-an-email", "password": "x", "full_name": "A", "phone": "98000"}
    )
    fields = {d["field"] for d in resp.json()["error"]["details"]}
    assert resp.status_code == 422 and {"email", "full_name", "phone"} <= fields


def test_registration_rate_limit_per_ip(make_app: Any) -> None:
    with TestClient(make_app(registrations_per_ip_per_hour=2), base_url="https://testserver") as c:
        headers = {"X-Forwarded-For": "203.0.113.77"}
        for _ in range(2):
            r = c.post(
                "/api/v1/auth/register",
                headers=headers,
                json={"email": unique_email(), "password": "Correct-Horse-2026!", "full_name": "Rate Test"},
            )
            assert r.status_code == 201
        blocked = c.post(
            "/api/v1/auth/register",
            headers=headers,
            json={"email": unique_email(), "password": "Correct-Horse-2026!", "full_name": "Rate Test"},
        )
        assert blocked.status_code == 429 and blocked.headers["retry-after"] == "3600"


# ---- ID-02 ----------------------------------------------------------------------------------
def test_login_returns_token_and_secure_cookie(client: TestClient, keys: Any) -> None:
    resp = client.post("/api/v1/auth/login", json={"email": CLIENT, "password": DEMO_PASSWORD})
    assert resp.status_code == 200
    body = resp.json()
    assert body["token_type"] == "Bearer" and body["expires_in"] == 900
    assert body["user"]["role"] == "CLIENT" and body["user"]["full_name"] == "Arjun Sample"
    cookie = resp.headers["set-cookie"]
    for attr in ("refresh_token=", "HttpOnly", "Secure", "SameSite=strict", "Path=/api/v1/auth", "Max-Age=604800"):
        assert attr.lower() in cookie.lower()
    claims = jwt.decode(body["access_token"], options={"verify_signature": False})
    assert claims["typ"] == "access" and claims["role"] == "CLIENT" and claims["iss"] == "identity-service"
    assert "email" not in claims and "pwd_change" not in claims


def test_lockout_after_five_failures(client: TestClient) -> None:  # T-ID-04
    email = unique_email("lock")
    register(client, email)
    for attempt in range(5):
        r = client.post("/api/v1/auth/login", json={"email": email, "password": "Wrong-password-123"})
        assert r.status_code == 401, attempt
    locked = client.post("/api/v1/auth/login", json={"email": email, "password": "Correct-Horse-2026!"})
    assert locked.status_code == 423 and locked.json()["error"]["code"] == "ACCOUNT_LOCKED"
    assert locked.json()["error"]["details"][0]["field"] == "locked_until"


def test_unknown_email_and_wrong_password_look_identical(client: TestClient) -> None:  # T-ID-05
    email = unique_email("timing")
    register(client, email)
    t0 = time.perf_counter()
    unknown = client.post("/api/v1/auth/login", json={"email": unique_email("nobody"), "password": "Whatever-1234"})
    t_unknown = time.perf_counter() - t0
    t0 = time.perf_counter()
    wrong = client.post("/api/v1/auth/login", json={"email": email, "password": "Whatever-1234"})
    t_wrong = time.perf_counter() - t0
    assert unknown.status_code == wrong.status_code == 401
    strip = lambda r: {k: v for k, v in r.json()["error"].items() if k != "request_id"}  # noqa: E731
    assert strip(unknown) == strip(wrong)
    assert t_unknown > 0.4 * t_wrong  # both perform an Argon2 verification


def test_disabled_account_cannot_log_in(client: TestClient, admin: dict[str, str]) -> None:
    email = unique_email("disabled")
    user = register(client, email).json()["user"]
    detail = client.get(f"/api/v1/users/{user['id']}", headers=admin).json()
    r = client.post(
        f"/api/v1/users/{user['id']}/status",
        headers=admin,
        json={"status": "DISABLED", "reason": "Test disable", "version": detail["version"]},
    )
    assert r.status_code == 200
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": "Correct-Horse-2026!"})
    assert resp.status_code == 403 and resp.json()["error"]["code"] == "ACCOUNT_DISABLED"


# ---- ID-03 ----------------------------------------------------------------------------------
def test_refresh_rotates_cookie(client: TestClient) -> None:  # T-ID-06
    email = unique_email("rot")
    register(client, email)
    client.post("/api/v1/auth/login", json={"email": email, "password": "Correct-Horse-2026!"})
    first = client.cookies.get("refresh_token")
    resp = client.post("/api/v1/auth/refresh", headers=REFRESH_HEADERS)
    assert resp.status_code == 200 and resp.json()["user"]["role"] == "CLIENT"
    assert client.cookies.get("refresh_token") not in (None, first)


def test_refresh_requires_csrf_header(client: TestClient) -> None:
    client.post("/api/v1/auth/login", json={"email": CLIENT, "password": DEMO_PASSWORD})
    assert client.post("/api/v1/auth/refresh").status_code == 403


def test_refresh_without_cookie_is_401(client: TestClient) -> None:
    client.cookies.clear()
    resp = client.post("/api/v1/auth/refresh", headers=REFRESH_HEADERS)
    assert resp.status_code == 401 and resp.json()["error"]["code"] == "REFRESH_TOKEN_INVALID"
    assert resp.json()["error"]["request_id"]


def test_reuse_of_rotated_token_revokes_family(make_app: Any) -> None:  # T-ID-07
    with TestClient(make_app(refresh_reuse_grace_s=0), base_url="https://testserver") as c:
        email = unique_email("reuse")
        register(c, email)
        c.post("/api/v1/auth/login", json={"email": email, "password": "Correct-Horse-2026!"})
        stolen = c.cookies.get("refresh_token")
        assert c.post("/api/v1/auth/refresh", headers=REFRESH_HEADERS).status_code == 200
        legit = c.cookies.get("refresh_token")
        use_refresh_cookie(c, stolen)
        replay = c.post("/api/v1/auth/refresh", headers=REFRESH_HEADERS)
        assert replay.status_code == 401
        use_refresh_cookie(c, legit)
        assert c.post("/api/v1/auth/refresh", headers=REFRESH_HEADERS).status_code == 401  # family revoked
        # control: the cookie helper really sends cookies (a fresh login refreshes fine)
        c.post("/api/v1/auth/login", json={"email": email, "password": "Correct-Horse-2026!"})
        assert c.post("/api/v1/auth/refresh", headers=REFRESH_HEADERS).status_code == 200


def test_parallel_tab_within_grace_gets_a_session(client: TestClient) -> None:
    email = unique_email("tabs")
    register(client, email)
    client.post("/api/v1/auth/login", json={"email": email, "password": "Correct-Horse-2026!"})
    original = client.cookies.get("refresh_token")
    assert client.post("/api/v1/auth/refresh", headers=REFRESH_HEADERS).status_code == 200
    use_refresh_cookie(client, original)
    assert client.post("/api/v1/auth/refresh", headers=REFRESH_HEADERS).status_code == 200


# ---- ID-04 / ID-05 / ID-06 -----------------------------------------------------------------
def test_logout_revokes_current_session(client: TestClient) -> None:
    email = unique_email("logout")
    register(client, email)
    token = client.post("/api/v1/auth/login", json={"email": email, "password": "Correct-Horse-2026!"}).json()
    cookie = client.cookies.get("refresh_token")
    resp = client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {token['access_token']}"})
    assert resp.status_code == 204 and "max-age=0" in resp.headers["set-cookie"].lower()
    use_refresh_cookie(client, cookie)
    assert client.post("/api/v1/auth/refresh", headers=REFRESH_HEADERS).status_code == 401


def test_logout_all_revokes_every_session(client: TestClient) -> None:
    email = unique_email("all")
    register(client, email)
    client.post("/api/v1/auth/login", json={"email": email, "password": "Correct-Horse-2026!"})
    other_session = client.cookies.get("refresh_token")
    token = client.post("/api/v1/auth/login", json={"email": email, "password": "Correct-Horse-2026!"}).json()
    assert (
        client.post("/api/v1/auth/logout-all", headers={"Authorization": f"Bearer {token['access_token']}"}).status_code
        == 204
    )
    use_refresh_cookie(client, other_session)
    assert client.post("/api/v1/auth/refresh", headers=REFRESH_HEADERS).status_code == 401


def test_change_password_flow(client: TestClient) -> None:
    email = unique_email("chpw")
    register(client, email)
    token = client.post("/api/v1/auth/login", json={"email": email, "password": "Correct-Horse-2026!"}).json()
    h = {"Authorization": f"Bearer {token['access_token']}"}
    wrong = client.post(
        "/api/v1/auth/change-password",
        headers=h,
        json={"current_password": "nope-nope-nope", "new_password": "Brand-New-Pass-2026"},
    )
    assert wrong.status_code == 401
    same = client.post(
        "/api/v1/auth/change-password",
        headers=h,
        json={"current_password": "Correct-Horse-2026!", "new_password": "Correct-Horse-2026!"},
    )
    assert same.status_code == 422
    ok = client.post(
        "/api/v1/auth/change-password",
        headers=h,
        json={"current_password": "Correct-Horse-2026!", "new_password": "Brand-New-Pass-2026"},
    )
    assert ok.status_code == 204
    assert (
        client.post("/api/v1/auth/login", json={"email": email, "password": "Correct-Horse-2026!"}).status_code == 401
    )
    assert (
        client.post("/api/v1/auth/login", json={"email": email, "password": "Brand-New-Pass-2026"}).status_code == 200
    )


# ---- ID-08 ----------------------------------------------------------------------------------
def test_service_token_scopes(client: TestClient, keys: Any) -> None:
    ok = client.post(
        "/internal/auth/service-token",
        json={
            "client_id": "application-service",
            "client_secret": "application-secret",
            "scopes": ["products.read", "assignments.check"],
        },
    )
    assert ok.status_code == 200 and ok.json()["scope"] == "assignments.check products.read"
    claims = jwt.decode(ok.json()["access_token"], options={"verify_signature": False})
    assert claims["role"] == "SERVICE" and claims["typ"] == "service" and claims["sub"] == "application-service"
    too_much = client.post(
        "/internal/auth/service-token",
        json={"client_id": "agent-service", "client_secret": "agent-secret", "scopes": ["applications.read"]},
    )
    assert too_much.status_code == 403 and too_much.json()["error"]["code"] == "SCOPE_NOT_ALLOWED"
    bad_secret = client.post(
        "/internal/auth/service-token",
        json={"client_id": "agent-service", "client_secret": "wrong", "scopes": ["users.read"]},
    )
    assert bad_secret.status_code == 401
    unknown = client.post(
        "/internal/auth/service-token", json={"client_id": "ai-service", "client_secret": "", "scopes": ["users.read"]}
    )
    assert unknown.status_code in (401, 422)
