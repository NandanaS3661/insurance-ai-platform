"""Gateway routing tests.

Static tests (always run): parse the nginx configuration and check the SDD routing table, the internal-endpoint
block, upload limits and rate limits.
Live tests (run when GATEWAY_URL is set, e.g. against Docker Compose): send real requests through nginx.
"""

from __future__ import annotations

import os
import re
import urllib.error
import urllib.request
from pathlib import Path

import pytest

GATEWAY_DIR = Path(__file__).resolve().parents[1]
CONF = (GATEWAY_DIR / "conf.d" / "gateway.conf").read_text()
MAIN = (GATEWAY_DIR / "nginx.conf").read_text()

# SDD §1.1 — public prefix → upstream variable
EXPECTED_ROUTES = {
    "/api/v1/auth/": "$identity",
    "/api/v1/users": "$identity",
    "/api/v1/roles": "$identity",
    "/api/v1/products": "$product",
    "/api/v1/quotes": "$product",
    "/api/v1/agents": "$agent",
    "/api/v1/assignments": "$agent",
    "/api/v1/applications": "$application",
    "/api/v1/policies": "$policy_claims",
    "/api/v1/claims": "$policy_claims",
    "/api/v1/ai": "$ai",
}

UPSTREAMS = {
    "$identity": "identity-user-service",
    "$product": "insurance-product-service",
    "$agent": "agent-service",
    "$application": "application-service",
    "$policy_claims": "policy-claims-service",
    "$ai": "ai-assistance-service",
}


def _locations() -> list[tuple[str, str, str]]:
    """Return ``(modifier, path, body)`` for every location block (brace-aware)."""
    out = []
    for m in re.finditer(r"location\s+(=|\^~|~)?\s*(\S+)\s*\{", CONF):
        depth, i = 1, m.end()
        while depth:
            depth += {"{": 1, "}": -1}.get(CONF[i], 0)
            i += 1
        out.append((m.group(1) or "", m.group(2), CONF[m.end() : i - 1]))
    return out


def _route_for(path: str) -> str | None:
    """nginx location selection: exact match; else longest prefix — used directly if it is ``^~``; otherwise the
    first matching regex in file order wins; otherwise the longest prefix."""
    locs = _locations()
    for mod, loc, body in locs:
        if mod == "=" and loc == path:
            return body
    prefixes = [(loc, mod, body) for mod, loc, body in locs if mod in ("^~", "") and path.startswith(loc)]
    longest = max(prefixes, key=lambda p: len(p[0]), default=None)
    if longest and longest[1] == "^~":
        return longest[2]
    for mod, loc, body in locs:
        if mod == "~" and re.search(loc, path):
            return body
    return longest[2] if longest else None


@pytest.mark.parametrize(("prefix", "upstream"), sorted(EXPECTED_ROUTES.items()))
def test_every_sdd_prefix_routes_to_its_service(prefix: str, upstream: str) -> None:
    body = _route_for(prefix + ("x" if prefix.endswith("/") else "/x"))
    assert body is not None and f"proxy_pass {upstream};" in body


def test_upstream_variables_point_at_compose_services() -> None:
    for var, host in UPSTREAMS.items():
        assert re.search(rf"set \{var}\s+http://{host}:8000;", CONF), var


@pytest.mark.parametrize(
    "path",
    ["/internal/users/123", "/internal/auth/service-token", "/internal/access", "/internal/quotes"],
)
def test_internal_endpoints_are_never_routed(path: str) -> None:
    body = _route_for(path)
    assert body is not None and "return 404" in body and "proxy_pass" not in body


def test_unknown_api_prefix_is_404() -> None:
    body = _route_for("/api/v1/unknown-thing")
    assert body is not None and "return 404" in body


def test_jwks_and_documents_routes() -> None:
    assert "proxy_pass $identity" in (_route_for("/.well-known/jwks.json") or "")
    for bucket in ("/application-documents/", "/claim-documents/"):
        body = _route_for(bucket + "abc/def") or ""
        assert "proxy_pass $minio" in body and "limit_except GET" in body


def test_upload_routes_allow_12mb_and_default_is_1mb() -> None:
    assert re.search(r"server \{.*?client_max_body_size 1m;", CONF, re.S)
    for path in ("/api/v1/applications/123/documents", "/api/v1/claims/123/documents"):
        body = _route_for(path) or ""
        assert "client_max_body_size 12m;" in body and "zone=upload" in body
    # other application/claim paths keep the 1 MB default
    assert "12m" not in (_route_for("/api/v1/applications/123/submit") or "")


def test_ai_message_route_uses_ai_rate_limit() -> None:
    assert "zone=ai" in (_route_for("/api/v1/ai/conversations/abc/messages") or "")
    assert "zone=api" in (_route_for("/api/v1/ai/conversations") or "")


def test_rate_limit_zones_match_sdd() -> None:
    zones = dict(re.findall(r"zone=(\w+):10m\s+rate=(\d+r/m)", MAIN))
    assert zones == {
        "login": "10r/m",
        "register": "1r/m",
        "refresh": "30r/m",
        "ai": "20r/m",
        "upload": "30r/m",
        "api": "300r/m",
    }
    assert "limit_req_status 429;" in MAIN


def test_request_id_header_forwarded() -> None:
    assert "proxy_set_header X-Request-ID      $correlation_id;" in CONF


# ---------------------------------------------------------------------------------------------
GATEWAY_URL = os.environ.get("GATEWAY_URL")
live = pytest.mark.skipif(not GATEWAY_URL, reason="set GATEWAY_URL to run live gateway tests")


def _get(path: str) -> tuple[int, dict[str, str], bytes]:
    req = urllib.request.Request(f"{GATEWAY_URL}{path}")  # noqa: S310 - test URL from env
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:  # noqa: S310
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as err:
        return err.code, dict(err.headers), err.read()


@live
def test_live_gateway_health_and_request_id() -> None:
    status, headers, _ = _get("/gateway/health")
    assert status == 200 and re.match(r"^[0-9a-f-]{36}$", headers.get("X-Request-ID", ""))


@live
def test_live_internal_blocked_and_jwks_routed() -> None:
    assert _get("/internal/users/00000000-0000-0000-0000-000000000000")[0] == 404
    status, _, body = _get("/.well-known/jwks.json")
    assert status == 200 and b'"keys"' in body
