"""API tests for the Insurance Product Service (SDD §3.15: T-PR-04 … T-PR-16, plus RBAC and admin flows)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.seed import PRODUCT_ID, QUOTE_ID, VERSION_ID

Headers = Callable[..., dict[str, str]]
HOSP = [{"coverage_code": "HOSPITALISATION", "sum_insured": 500000}]
OK_FACTORS = {"applicant_age": 36, "tobacco_user": True}
HOSP_MAIN = [{"coverage_code": "MAIN", "sum_insured": 200000}]


def ik() -> dict[str, str]:
    return {"Idempotency-Key": str(uuid4())}


def err(resp: Any) -> dict[str, Any]:
    return resp.json()["error"]


# ---- helpers to build a product through the admin API -------------------------------------------
COVERAGES = [
    {
        "code": "MAIN",
        "name": "Main cover",
        "description": "Test coverage",
        "is_mandatory": True,
        "sum_insured_min": 100000,
        "sum_insured_max": 500000,
        "sum_insured_step": 100000,
        "display_order": 1,
    }
]
FACTORS = [{"key": "applicant_age", "label": "Age", "type": "INTEGER", "required": True, "min": 0, "max": 120}]
RULES = [{"coverage_code": "MAIN", "rule_type": "BASE_RATE", "amount": "0.01", "description": "base 1%"}]
DOCS = [{"document_type": "IDENTITY_PROOF", "description": "Photo ID"}]


def create_product(client: TestClient, admin: dict[str, str], line: str = "MOTOR") -> dict[str, Any]:
    code = f"T-{uuid4().hex[:8].upper()}"
    resp = client.post(
        "/api/v1/products",
        json={"code": code, "name": f"Test {code}", "line": line, "short_description": "A product made by a test."},
        headers={**admin, **ik()},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def configure(
    client: TestClient, admin: dict[str, str], pid: str, vid: str, rules: list[dict[str, Any]] = RULES
) -> int:
    base = f"/api/v1/products/{pid}/versions/{vid}"
    version = client.get(base, headers=admin).json()["version"]
    steps: list[tuple[str, str, dict[str, Any]]] = [
        ("patch", base, {"term_months": 12, "rating_factors": FACTORS}),
        ("put", f"{base}/coverages", {"items": COVERAGES}),
        ("put", f"{base}/premium-rules", {"items": rules}),
        ("put", f"{base}/required-documents", {"items": DOCS}),
    ]
    for method, url, body in steps:
        resp = getattr(client, method)(url, json={**body, "version": version}, headers=admin)
        assert resp.status_code == 200, resp.text
        version = resp.json()["version"]
    return int(version)


def publish(client: TestClient, admin: dict[str, str], pid: str, vid: str, version: int) -> Any:
    return client.post(
        f"/api/v1/products/{pid}/versions/{vid}/publish", json={"version": version}, headers={**admin, **ik()}
    )


def live_product(client: TestClient, admin: dict[str, str]) -> tuple[str, str]:
    created = create_product(client, admin)
    pid, vid = created["product"]["id"], created["draft_version"]["id"]
    assert publish(client, admin, pid, vid, configure(client, admin, pid, vid)).status_code == 200
    version = client.get(f"/api/v1/products/{pid}", headers=admin).json()["product_version"]
    resp = client.post(f"/api/v1/products/{pid}/status", json={"status": "ACTIVE", "version": version}, headers=admin)
    assert resp.status_code == 200, resp.text
    return pid, vid


# ---- catalogue -------------------------------------------------------------------------------------
def test_public_catalogue_lists_only_active_products(client: TestClient, as_role: Headers) -> None:
    draft = create_product(client, as_role("ADMIN"))
    public = client.get("/api/v1/products").json()
    codes = {p["code"] for p in public["items"]}
    assert "DEMO-HLTH-BASIC" in codes and draft["product"]["code"] not in codes
    assert all(p["status"] == "ACTIVE" and "is_synthetic" not in p for p in public["items"])
    admin_view = client.get("/api/v1/products", params={"status": "DRAFT"}, headers=as_role("ADMIN")).json()
    assert draft["product"]["code"] in {p["code"] for p in admin_view["items"]}
    assert client.get("/api/v1/products", params={"status": "DRAFT"}).status_code == 403
    assert client.get("/api/v1/products", params={"q": "hlth"}).json()["total"] == 1


def test_product_detail_hides_rules_from_non_admins(client: TestClient, as_role: Headers) -> None:  # T-PR-11
    public = client.get(f"/api/v1/products/{PRODUCT_ID}", params={"include": "rules"}, headers=as_role("CLIENT"))
    assert public.status_code == 200
    version = public.json()["version"]
    assert version["coverages"][0]["code"] == "HOSPITALISATION" and "premium_rules" not in version
    assert {d["document_type"] for d in version["required_documents"]} == {"IDENTITY_PROOF", "AGE_PROOF"}
    admin = client.get(f"/api/v1/products/{PRODUCT_ID}", params={"include": "rules"}, headers=as_role("ADMIN")).json()
    assert [r["rule_type"] for r in admin["version"]["premium_rules"]] == ["BASE_RATE", "ADJUSTMENT", "MINIMUM_PREMIUM"]
    assert admin["version"]["premium_rules"][1]["amount"] == "1.25000000"
    draft = create_product(client, as_role("ADMIN"))
    assert client.get(f"/api/v1/products/{draft['product']['id']}").status_code == 404


def test_client_cannot_edit_rules(client: TestClient, as_role: Headers) -> None:  # T-PR-11
    url = f"/api/v1/products/{PRODUCT_ID}/versions/{VERSION_ID}/premium-rules"
    assert client.put(url, json={"version": 1, "items": []}, headers=as_role("CLIENT")).status_code == 403
    assert client.put(url, json={"version": 1, "items": []}).status_code == 401


def test_users_see_published_versions_only(client: TestClient, as_role: Headers) -> None:
    ok = client.get(f"/api/v1/products/{PRODUCT_ID}/versions/{VERSION_ID}", headers=as_role("AGENT"))
    assert ok.status_code == 200 and "premium_rules" not in ok.json()
    draft = create_product(client, as_role("ADMIN"))
    url = f"/api/v1/products/{draft['product']['id']}/versions/{draft['draft_version']['id']}"
    assert client.get(url, headers=as_role("CLIENT")).status_code == 404
    assert client.get(url, headers=as_role("ADMIN")).json()["premium_rules"] == []


# ---- pricing ---------------------------------------------------------------------------------------
def test_estimate_applies_rules(client: TestClient, as_role: Headers) -> None:
    resp = client.post(
        f"/api/v1/products/{PRODUCT_ID}/premium-estimate",
        json={"factors": OK_FACTORS, "coverages": HOSP},
        headers=as_role("CLIENT"),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["eligibility"] == {"eligible": True, "failures": []} and body["is_estimate"] is True
    assert body["premium"]["lines"][0]["amount"] == 9375.0 and body["premium"]["total"] == 9375.0


def test_estimate_derives_age_from_date_of_birth(client: TestClient, as_role: Headers) -> None:
    resp = client.post(
        f"/api/v1/products/{PRODUCT_ID}/eligibility-check",
        json={"factors": {"tobacco_user": False}, "applicant": {"date_of_birth": "1950-01-01"}},
        headers=as_role("CLIENT"),
    )
    assert resp.status_code == 200
    assert [f["code"] for f in resp.json()["failures"]] == ["AGE_OUT_OF_RANGE"]


def test_estimate_off_step_sum_insured(client: TestClient, as_role: Headers) -> None:  # T-PR-04
    resp = client.post(
        f"/api/v1/products/{PRODUCT_ID}/premium-estimate",
        json={"factors": OK_FACTORS, "coverages": [{"coverage_code": "HOSPITALISATION", "sum_insured": 125000}]},
        headers=as_role("CLIENT"),
    )
    assert resp.status_code == 422
    assert err(resp)["code"] == "VALIDATION_FAILED"
    assert err(resp)["details"][0]["code"] == "SUM_INSURED_INVALID"
    assert err(resp)["details"][0]["field"] == "coverages[0].sum_insured"


def test_estimate_reports_all_input_problems(client: TestClient, as_role: Headers) -> None:
    resp = client.post(
        f"/api/v1/products/{PRODUCT_ID}/premium-estimate",
        json={"factors": {"tobacco_user": "yes", "colour": "red"}, "coverages": []},
        headers=as_role("CLIENT"),
    )
    assert resp.status_code == 422
    fields = [d["field"] for d in err(resp)["details"]]
    assert fields == ["factors.colour", "factors.applicant_age", "factors.tobacco_user", "coverages", "coverages"]


def test_estimate_when_ineligible(client: TestClient, as_role: Headers) -> None:  # T-PR-05
    resp = client.post(
        f"/api/v1/products/{PRODUCT_ID}/premium-estimate",
        json={"factors": {"applicant_age": 70, "tobacco_user": False}, "coverages": HOSP},
        headers=as_role("CLIENT"),
    )
    assert resp.status_code == 200
    assert resp.json()["premium"] is None
    assert resp.json()["eligibility"]["failures"][0]["code"] == "AGE_OUT_OF_RANGE"


def test_pricing_requires_login(client: TestClient) -> None:
    resp = client.post(f"/api/v1/products/{PRODUCT_ID}/premium-estimate", json={"factors": {}, "coverages": HOSP})
    assert resp.status_code == 401


# ---- quotes ----------------------------------------------------------------------------------------
def test_create_quote_is_idempotent(client: TestClient, as_role: Headers) -> None:  # T-PR-06
    headers = {**as_role("CLIENT"), **ik()}
    body = {"product_id": str(PRODUCT_ID), "factors": OK_FACTORS, "coverages": HOSP}
    first = client.post("/api/v1/quotes", json=body, headers=headers)
    second = client.post("/api/v1/quotes", json=body, headers=headers)
    assert first.status_code == 201 and second.status_code == 201, first.text
    assert first.json() == second.json() and second.headers["Idempotent-Replay"] == "true"
    quote = first.json()
    assert quote["quote_number"].startswith("Q-") and quote["total_premium"] == 9375.0
    assert quote["client_id"] == quote["requested_by"] and quote["effective_status"] == "ISSUED"
    assert quote["selected_coverages"][0]["code"] == "HOSPITALISATION"
    other = client.post(
        "/api/v1/quotes", json={**body, "factors": {**OK_FACTORS, "tobacco_user": False}}, headers=headers
    )
    assert other.status_code == 409 and err(other)["code"] == "IDEMPOTENCY_KEY_REUSED"
    listed = client.get("/api/v1/quotes", headers=as_role("CLIENT")).json()
    assert [q["id"] for q in listed["items"]].count(quote["id"]) == 1


def test_quote_refused_when_ineligible(client: TestClient, as_role: Headers) -> None:
    resp = client.post(
        "/api/v1/quotes",
        json={
            "product_id": str(PRODUCT_ID),
            "factors": {"applicant_age": 10, "tobacco_user": False},
            "coverages": HOSP,
        },
        headers={**as_role("CLIENT"), **ik()},
    )
    assert resp.status_code == 422 and err(resp)["code"] == "PRODUCT_NOT_ELIGIBLE"
    assert err(resp)["details"][0]["code"] == "AGE_OUT_OF_RANGE"


def test_quote_requires_idempotency_key(client: TestClient, as_role: Headers) -> None:
    resp = client.post(
        "/api/v1/quotes",
        json={"product_id": str(PRODUCT_ID), "factors": OK_FACTORS, "coverages": HOSP},
        headers=as_role("CLIENT"),
    )
    assert resp.status_code == 400 and err(resp)["code"] == "IDEMPOTENCY_KEY_REQUIRED"


def test_agent_quote_is_illustrative(client: TestClient, as_role: Headers) -> None:
    resp = client.post(
        "/api/v1/quotes",
        json={"product_id": str(PRODUCT_ID), "factors": OK_FACTORS, "coverages": HOSP},
        headers={**as_role("AGENT"), **ik()},
    )
    assert resp.status_code == 201 and resp.json()["client_id"] is None
    assert client.get(f"/api/v1/quotes/{resp.json()['id']}", headers=as_role("AGENT")).status_code == 200
    assert client.get("/api/v1/quotes", headers=as_role("AGENT")).status_code == 403


def test_quote_visibility(client: TestClient, as_role: Headers) -> None:  # T-PR-15
    own = client.get(f"/api/v1/quotes/{QUOTE_ID}", headers=as_role("CLIENT"))
    assert own.status_code == 200 and own.json()["total_premium"] == 7500.0 and own.json()["version_no"] == 1
    stranger = as_role("CLIENT", str(uuid4()))
    assert client.get(f"/api/v1/quotes/{QUOTE_ID}", headers=stranger).status_code == 404
    assert client.get(f"/api/v1/quotes/{QUOTE_ID}", headers=as_role("AGENT")).status_code == 404
    assert client.get(f"/api/v1/quotes/{QUOTE_ID}", headers=as_role("ADMIN")).status_code == 200
    assert client.get("/api/v1/quotes", headers=stranger).json()["total"] == 0


# ---- internal quotes -------------------------------------------------------------------------------
def internal_quote(client: TestClient, as_service: Headers, product_id: Any = None) -> Any:
    if product_id is None:  # the seeded demo product: age derived from the date of birth
        inputs: dict[str, Any] = {
            "product_id": str(PRODUCT_ID),
            "factors": {"tobacco_user": False},
            "applicant": {"date_of_birth": "1990-04-12"},
            "coverages": HOSP,
        }
    else:  # products built by these tests
        inputs = {"product_id": str(product_id), "factors": {"applicant_age": 30}, "coverages": HOSP_MAIN}
    return client.post(
        "/internal/quotes",
        json={
            **inputs,
            "purpose": "APPLICATION",
            "client_id": str(uuid4()),
            "requested_by": str(uuid4()),
            "requested_by_role": "CLIENT",
        },
        headers={**as_service("products.quote"), **ik()},
    )


def test_internal_quote_and_accept(client: TestClient, as_service: Headers) -> None:  # T-PR-12
    created = internal_quote(client, as_service)
    assert created.status_code == 201, created.text
    quote = created.json()
    assert quote["purpose"] == "APPLICATION" and quote["input_factors"]["applicant_age"] >= 36
    url = f"/internal/quotes/{quote['id']}/accept"
    ref_a = {"reference_type": "APPLICATION", "reference_id": str(uuid4())}
    headers = as_service("products.quote")
    first = client.post(url, json=ref_a, headers=headers)
    assert first.status_code == 200 and first.json()["effective_status"] == "ACCEPTED"
    assert client.post(url, json=ref_a, headers=headers).status_code == 200  # same binding: idempotent
    ref_b = {"reference_type": "APPLICATION", "reference_id": str(uuid4())}
    second = client.post(url, json=ref_b, headers=headers)
    assert second.status_code == 409 and err(second)["code"] == "QUOTE_ALREADY_ACCEPTED"


def test_accept_expired_quote(client: TestClient, as_service: Headers, database: tuple[str, str]) -> None:  # T-PR-13
    import psycopg

    quote = internal_quote(client, as_service).json()
    with psycopg.connect(database[1].replace("postgresql+psycopg", "postgresql")) as conn:
        conn.execute(
            "UPDATE quotes SET created_at = now() - interval '40 days', valid_until = now() - interval '1 day' "
            "WHERE id = %s",
            (quote["id"],),
        )
    resp = client.post(
        f"/internal/quotes/{quote['id']}/accept",
        json={"reference_type": "APPLICATION", "reference_id": str(uuid4())},
        headers=as_service("products.quote"),
    )
    assert resp.status_code == 409 and err(resp)["code"] == "QUOTE_EXPIRED"


def test_internal_endpoints_require_scopes(client: TestClient, as_service: Headers, as_role: Headers) -> None:
    url = f"/internal/product-versions/{VERSION_ID}"
    assert client.get(url, headers=as_role("ADMIN")).status_code == 403
    assert client.get(url, headers=as_service("products.quote")).status_code == 403
    snap = client.get(url, headers=as_service("products.read"))
    assert snap.status_code == 200 and snap.json()["product"]["code"] == "DEMO-HLTH-BASIC"
    assert "premium_rules" not in snap.json()


def test_internal_snapshots_match_consumer_contract(client: TestClient, as_service: Headers) -> None:  # T-PR-14
    read = as_service("products.read")
    current = client.get(f"/internal/products/{PRODUCT_ID}", headers=read).json()
    by_version = client.get(f"/internal/product-versions/{VERSION_ID}", headers=read).json()
    assert current == by_version
    # Fields that Application (§5) and Policy and Claims (§6) copy into their snapshots.
    for key in (
        "id",
        "version_no",
        "currency",
        "term_months",
        "renewal_window_days",
        "coverages",
        "required_documents",
        "rating_factors",
    ):
        assert key in current
    assert set(current["product"]) == {"id", "code", "name", "line", "status"}
    assert set(current["coverages"][0]) >= {"id", "code", "name", "sum_insured_min", "deductible_amount"}
    quote = internal_quote(client, as_service).json()
    assert set(quote) >= {
        "id",
        "quote_number",
        "product_version_id",
        "total_premium",
        "currency",
        "valid_until",
        "premium_breakdown",
        "selected_coverages",
        "input_factors",
    }
    elig = client.post(
        f"/internal/products/{PRODUCT_ID}/eligibility-check",
        json={"factors": {"applicant_age": 30, "tobacco_user": False}},
        headers=read,
    )
    assert elig.json()["eligible"] is True and elig.json()["product_status"] == "ACTIVE"


# ---- admin lifecycle -------------------------------------------------------------------------------
def test_create_product_conflicts_and_idempotency(client: TestClient, as_role: Headers) -> None:
    admin = as_role("ADMIN")
    headers = {**admin, **ik()}
    body = {"code": "T-DUP-01", "name": "Duplicate", "line": "HOME", "short_description": "Duplicate test product."}
    first = client.post("/api/v1/products", json=body, headers=headers)
    assert first.status_code == 201
    assert first.json()["draft_version"]["version_no"] == 1 and first.json()["product"]["status"] == "DRAFT"
    assert client.post("/api/v1/products", json=body, headers=headers).json() == first.json()
    dup = client.post("/api/v1/products", json=body, headers={**admin, **ik()})
    assert dup.status_code == 409 and err(dup)["code"] == "PRODUCT_CODE_EXISTS"


def test_publish_requires_base_rule(client: TestClient, as_role: Headers) -> None:  # T-PR-09
    admin = as_role("ADMIN")
    created = create_product(client, admin)
    pid, vid = created["product"]["id"], created["draft_version"]["id"]
    version = configure(client, admin, pid, vid, rules=[])
    check = client.post(f"/api/v1/products/{pid}/versions/{vid}/validate", headers=admin).json()
    assert check["ready_to_publish"] is False and [i["code"] for i in check["issues"]] == ["MISSING_BASE_RULE"]
    resp = publish(client, admin, pid, vid, version)
    assert resp.status_code == 422 and err(resp)["code"] == "VERSION_NOT_READY"
    activate = client.post(f"/api/v1/products/{pid}/status", json={"status": "ACTIVE", "version": 1}, headers=admin)
    assert activate.status_code == 409 and err(activate)["code"] == "NO_PUBLISHED_VERSION"


def test_draft_edit_rules(client: TestClient, as_role: Headers) -> None:
    admin = as_role("ADMIN")
    created = create_product(client, admin)
    pid, vid = created["product"]["id"], created["draft_version"]["id"]
    version = configure(client, admin, pid, vid)
    base = f"/api/v1/products/{pid}/versions/{vid}"
    stale = client.put(f"{base}/coverages", json={"version": version - 1, "items": COVERAGES}, headers=admin)
    assert stale.status_code == 409 and err(stale)["code"] == "VERSION_CONFLICT"
    in_use = client.put(
        f"{base}/coverages", json={"version": version, "items": [{**COVERAGES[0], "code": "OTHER"}]}, headers=admin
    )
    assert in_use.status_code == 422 and err(in_use)["code"] == "COVERAGE_IN_USE"
    adjust = [
        *RULES,
        {
            "coverage_code": "MAIN",
            "rule_type": "ADJUSTMENT",
            "factor_key": "applicant_age",
            "operator": "GT",
            "comparison_value": 50,
            "adjustment_method": "MULTIPLY",
            "amount": "1.5",
            "description": "older",
        },
    ]
    resp = client.put(f"{base}/premium-rules", json={"version": version, "items": adjust}, headers=admin)
    assert resp.status_code == 200
    version = resp.json()["version"]
    factor_in_use = client.patch(base, json={"version": version, "rating_factors": []}, headers=admin)
    assert factor_in_use.status_code == 422 and err(factor_in_use)["code"] == "FACTOR_IN_USE"
    bad = [
        {
            "coverage_code": "MAIN",
            "rule_type": "ADJUSTMENT",
            "factor_key": "applicant_age",
            "operator": "BETWEEN",
            "comparison_value": [60],
            "adjustment_method": "ADD",
            "amount": "5",
            "description": "bad between",
        },
        {"rule_type": "TAX_PERCENT", "amount": "18", "description": "tax as percent"},
        {"coverage_code": "MAIN", "rule_type": "FIXED_BASE", "amount": "100", "description": "second base"},
        {"coverage_code": "MAIN", "rule_type": "BASE_RATE", "amount": "0.01", "description": "base"},
    ]
    resp = client.put(f"{base}/premium-rules", json={"version": version, "items": bad}, headers=admin)
    assert resp.status_code == 422
    assert [d["field"] for d in err(resp)["details"]] == ["items[0].comparison_value", "items[1].amount", "items"]
    sim = client.post(
        f"{base}/simulate",
        json={"factors": {"applicant_age": 55}, "coverages": [{"coverage_code": "MAIN", "sum_insured": 200000}]},
        headers=admin,
    )
    assert sim.status_code == 200 and sim.json()["result"]["premium"]["total"] == 3000.0


def test_publish_v2_retires_v1(client: TestClient, as_role: Headers, as_service: Headers) -> None:  # T-PR-10
    admin = as_role("ADMIN")
    pid, v1 = live_product(client, admin)
    old_quote = internal_quote(client, as_service, pid)
    assert old_quote.status_code == 201, old_quote.text
    draft = client.post(f"/api/v1/products/{pid}/versions", json={}, headers={**admin, **ik()})
    assert draft.status_code == 201
    v2 = draft.json()
    assert v2["version_no"] == 2 and v2["based_on_version_id"] == v1 and v2["status"] == "DRAFT"
    assert [r["coverage_code"] for r in v2["premium_rules"]] == ["MAIN"]  # rules remapped to the copied coverage
    again = client.post(f"/api/v1/products/{pid}/versions", json={}, headers={**admin, **ik()})
    assert again.status_code == 409 and err(again)["code"] == "DRAFT_ALREADY_EXISTS"
    rules = [{**RULES[0], "amount": "0.02"}]
    resp = client.put(
        f"/api/v1/products/{pid}/versions/{v2['id']}/premium-rules",
        json={"version": v2["version"], "items": rules},
        headers=admin,
    )
    sim = client.post(
        f"/api/v1/products/{pid}/versions/{v2['id']}/simulate",
        json={"factors": {"applicant_age": 30}, "coverages": HOSP_MAIN, "compare_with_version_id": v1},
        headers=admin,
    ).json()
    assert sim["result"]["premium"]["total"] == 4000.0 and sim["comparison"]["premium"]["total"] == 2000.0
    published = publish(client, admin, pid, v2["id"], resp.json()["version"])
    assert published.status_code == 200, published.text
    versions = {
        v["version_no"]: v for v in client.get(f"/api/v1/products/{pid}/versions", headers=admin).json()["items"]
    }
    assert versions[1]["status"] == "RETIRED" and versions[1]["retired_at"] and versions[2]["status"] == "PUBLISHED"
    detail = client.get(f"/api/v1/products/{pid}").json()
    assert detail["current_version"]["id"] == v2["id"] and detail["version"]["version_no"] == 2
    old = client.get(f"/api/v1/quotes/{old_quote.json()['id']}", headers=as_role("ADMIN")).json()
    assert old["product_version_id"] == v1 and old["version_no"] == 1 and old["effective_status"] == "ISSUED"
    edit_published = client.put(
        f"/api/v1/products/{pid}/versions/{v2['id']}/required-documents",
        json={"version": 99, "items": []},
        headers=admin,
    )
    assert edit_published.status_code == 409 and err(edit_published)["code"] == "VERSION_NOT_EDITABLE"
    stats = client.get("/api/v1/products/stats", headers=admin).json()
    assert stats["products_by_status"]["ACTIVE"] >= 2 and stats["quotes_last_30_days"]
    audit = client.get(
        "/api/v1/products/audit-events", params={"action": "PRODUCT_VERSION_PUBLISHED"}, headers=admin
    ).json()
    assert audit["total"] >= 2


def test_inactive_product_cannot_be_quoted(client: TestClient, as_role: Headers) -> None:  # T-PR-16
    admin = as_role("ADMIN")
    pid, _ = live_product(client, admin)
    version = client.get(f"/api/v1/products/{pid}", headers=admin).json()["product_version"]
    off = client.post(
        f"/api/v1/products/{pid}/status",
        json={"status": "INACTIVE", "reason": "test", "version": version},
        headers=admin,
    )
    assert off.status_code == 200 and off.json()["status"] == "INACTIVE"
    resp = client.post(
        f"/api/v1/products/{pid}/premium-estimate",
        json={"factors": {"applicant_age": 30}, "coverages": HOSP_MAIN},
        headers=as_role("CLIENT"),
    )
    assert resp.status_code == 409 and err(resp)["code"] == "PRODUCT_INACTIVE"
    assert client.get(f"/api/v1/products/{pid}").status_code == 404


def test_delete_only_unpublished_products(client: TestClient, as_role: Headers) -> None:
    admin = as_role("ADMIN")
    draft = create_product(client, admin)["product"]
    assert client.delete(f"/api/v1/products/{draft['id']}", params={"version": 1}, headers=admin).status_code == 204
    assert client.get(f"/api/v1/products/{draft['id']}/versions", headers=admin).status_code == 200
    gone = client.post(f"/api/v1/products/{draft['id']}/status", json={"status": "ACTIVE", "version": 2}, headers=admin)
    assert gone.status_code == 404
    pid, _ = live_product(client, admin)
    version = client.get(f"/api/v1/products/{pid}", headers=admin).json()["product_version"]
    resp = client.delete(f"/api/v1/products/{pid}", params={"version": version}, headers=admin)
    assert resp.status_code == 409 and err(resp)["code"] == "PRODUCT_HAS_PUBLISHED_VERSION"


@pytest.mark.parametrize("role", ["CLIENT", "AGENT"])
def test_admin_endpoints_forbidden_for_other_roles(client: TestClient, as_role: Headers, role: str) -> None:
    headers = {**as_role(role), **ik()}
    body = {"code": "T-NOPE", "name": "Nope", "line": "HOME", "short_description": "Not allowed to create."}
    assert client.post("/api/v1/products", json=body, headers=headers).status_code == 403
    assert client.get("/api/v1/products/stats", headers=headers).status_code == 403
    assert client.get("/api/v1/products/audit-events", headers=headers).status_code == 403
