"""Product catalogue, pricing and admin configuration endpoints PR-01…PR-22, PR-STA (SDD §3.10)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import service
from app.models import Product, ProductVersion
from app.schemas import (
    CreateProductRequest,
    EligibilityRequest,
    EstimateRequest,
    NewDraftRequest,
    ProductPatch,
    ProductStatusRequest,
    PublishRequest,
    ReplaceCoverages,
    ReplaceEligibilityRules,
    ReplacePremiumRules,
    ReplaceRequiredDocuments,
    SimulateRequest,
    VersionPatch,
    product_admin_fields,
    product_summary,
    version_admin,
    version_list_item,
    version_public,
)
from insurance_shared.common import (
    PageParams,
    add_event,
    begin_idempotent,
    complete_idempotent,
    conflict,
    forbidden,
    get_session,
    idempotency_key_header,
    not_found,
    outbox_counts,
    page_params,
    page_response,
    paginate,
    parse_sort,
    record_audit,
)
from insurance_shared.security import ALL_USERS, Principal, optional_principal, public_endpoint, require_roles

router = APIRouter(prefix="/api/v1/products", tags=["products"])
admin_only = require_roles("ADMIN")
any_user = require_roles(*ALL_USERS)


def _is_admin(principal: Principal | None) -> bool:
    return principal is not None and not principal.is_service and principal.role == "ADMIN"


async def _audit(
    session: AsyncSession, admin: Principal, action: str, entity_type: str, entity_id: Any, **meta: Any
) -> None:
    await record_audit(
        session,
        actor_id=admin.user_id,
        actor_role="ADMIN",
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        metadata=meta,
    )


async def _admin_product(session: AsyncSession, product: Product) -> dict[str, Any]:
    current = None
    if product.current_version_id:
        current = (await service.headers_by_id(session, {product.current_version_id}))[product.current_version_id]
    return {**product_summary(product, current), **product_admin_fields(product)}


# ---- catalogue (public / users) -----------------------------------------------------------------
@router.get("", dependencies=[Depends(public_endpoint)])
async def list_products(
    line: Literal["HEALTH", "LIFE", "MOTOR", "HOME"] | None = None,
    q: str | None = Query(None, min_length=2, max_length=100),
    status_: Literal["DRAFT", "ACTIVE", "INACTIVE"] | None = Query(None, alias="status"),
    include_deleted: bool = False,
    sort: str | None = None,
    params: PageParams = Depends(page_params),
    principal: Principal | None = Depends(optional_principal),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """PR-01 — list products. Non-admins only ever see ACTIVE products."""
    admin = _is_admin(principal)
    if not admin and ((status_ and status_ != "ACTIVE") or include_deleted):
        raise forbidden()
    stmt = select(Product)
    if not (admin and include_deleted):
        stmt = stmt.where(Product.deleted_at.is_(None))
    if not admin:
        stmt = stmt.where(Product.status == "ACTIVE")
    elif status_:
        stmt = stmt.where(Product.status == status_)
    if line:
        stmt = stmt.where(Product.line == line)
    if q:
        pattern = f"%{q.lower()}%"
        stmt = stmt.where(or_(func.lower(Product.name).like(pattern), func.lower(Product.code).like(pattern)))
    allowed = {"name": func.lower(Product.name), "created_at": Product.created_at, "code": Product.code}
    stmt = stmt.order_by(*parse_sort(sort, allowed, "name"), Product.id)
    products, total = await paginate(session, stmt, params)
    headers = await service.headers_by_id(session, {p.current_version_id for p in products if p.current_version_id})
    items = []
    for p in products:
        item = product_summary(p, headers.get(p.current_version_id) if p.current_version_id else None)
        items.append({**item, **product_admin_fields(p)} if admin else item)
    return page_response(items, params, total)


@router.get("/stats", dependencies=[Depends(admin_only)])
async def product_stats(session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    """PR-STA — product and quote statistics."""
    return {**(await service.stats(session)), "outbox": await outbox_counts(session)}


@router.get("/{product_id}", dependencies=[Depends(public_endpoint)])
async def get_product(
    product_id: UUID,
    include: Literal["rules"] | None = None,
    principal: Principal | None = Depends(optional_principal),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """PR-02 — product with its published version. Rules only for ADMIN with ``include=rules``."""
    admin = _is_admin(principal)
    product = await service.get_product(session, product_id, include_deleted=admin)
    if not admin and product.status != "ACTIVE":
        raise not_found("product")
    current = await service.current_version(session, product)
    body = product_summary(product, current)
    if admin:
        body.update(product_admin_fields(product))
        body["version"] = (
            (version_admin(current) if include == "rules" else version_public(current)) if current else None
        )
        # the admin product payload keeps its own optimistic-lock "version" under product_version
        body["product_version"] = product.version
    else:
        body["version"] = version_public(current) if current else None
    return body


@router.get("/{product_id}/versions", dependencies=[Depends(admin_only)])
async def list_versions(product_id: UUID, session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    """PR-03 — all versions of a product, newest first."""
    await service.get_product(session, product_id, include_deleted=True)
    rows = await session.scalars(
        select(ProductVersion).where(ProductVersion.product_id == product_id).order_by(ProductVersion.version_no.desc())
    )
    return {"items": [version_list_item(v) for v in rows]}


@router.get("/{product_id}/versions/{version_id}")
async def get_version(
    product_id: UUID,
    version_id: UUID,
    principal: Principal = Depends(any_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """PR-04 — ADMIN sees any version with rules; users see published/retired versions without rules."""
    version = await service.get_version(session, version_id, product_id=product_id)
    if principal.role == "ADMIN":
        return version_admin(version)
    if version.status == "DRAFT":
        raise not_found("product_version", "Product version not found.")
    return version_public(version)


@router.post("/{product_id}/eligibility-check")
async def eligibility_check(
    product_id: UUID,
    body: EligibilityRequest,
    _user: Principal = Depends(any_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """PR-05 — eligibility for the given factors (nothing stored)."""
    _, version = await service.sellable(session, product_id)
    result = service.evaluate_eligibility(version, body)
    return {**result, "product_version_id": str(version.id), "evaluated_at": datetime.now(UTC).isoformat()}


@router.post("/{product_id}/premium-estimate")
async def premium_estimate(
    product_id: UUID,
    body: EstimateRequest,
    _user: Principal = Depends(any_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """PR-09 — live estimate; ineligible inputs return the reasons and no price."""
    _, version = await service.sellable(session, product_id)
    result = service.evaluate(version, body)
    return {
        "eligibility": result.eligibility,
        "premium": result.premium,
        "is_estimate": True,
        "product_version_id": str(version.id),
    }


# ---- admin: products ----------------------------------------------------------------------------
@router.post("", status_code=status.HTTP_201_CREATED)
async def create_product(
    body: CreateProductRequest,
    key: UUID = Depends(idempotency_key_header),
    admin: Principal = Depends(admin_only),
    session: AsyncSession = Depends(get_session),
) -> Any:
    """PR-10 — create a product (DRAFT) and its draft version 1."""
    endpoint = "POST /api/v1/products"
    replay = await begin_idempotent(session, key, admin.sub, endpoint, body.model_dump(mode="json"))
    if replay:
        return replay.as_response()
    product, draft = await service.create_product(session, body, admin.user_id)
    await _audit(session, admin, "PRODUCT_CREATED", "PRODUCT", product.id, code=product.code, line=product.line)
    response = {"product": await _admin_product(session, product), "draft_version": version_admin(draft)}
    await complete_idempotent(session, key, admin.sub, endpoint, 201, response)
    await session.commit()
    return JSONResponse(response, status_code=201)


@router.patch("/{product_id}")
async def update_product(
    product_id: UUID,
    body: ProductPatch,
    admin: Principal = Depends(admin_only),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """PR-11 — edit name and short description."""
    product = await service.get_product(session, product_id, lock=True)
    service.check_version(product.version, body.version)
    changes = body.model_dump(exclude_unset=True, exclude={"version"}, exclude_none=True)
    changed = sorted(k for k, v in changes.items() if getattr(product, k) != v)
    for k in changed:
        setattr(product, k, changes[k])
    if changed:
        service.bump(product)
        await _audit(session, admin, "PRODUCT_UPDATED", "PRODUCT", product.id, fields=changed)
    await session.commit()
    await session.refresh(product)
    return await _admin_product(session, product)


@router.post("/{product_id}/status")
async def change_status(
    product_id: UUID,
    body: ProductStatusRequest,
    admin: Principal = Depends(admin_only),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """PR-12 — activate or deactivate. ACTIVE requires a published version."""
    product = await service.get_product(session, product_id, lock=True)
    service.check_version(product.version, body.version)
    if body.status == "ACTIVE" and product.current_version_id is None:
        raise conflict("NO_PUBLISHED_VERSION", "Publish a version before activating the product.")
    if product.status != body.status:
        previous = product.status
        product.status = body.status
        product.status_reason = body.reason
        service.bump(product)
        await add_event(
            session,
            producer=service.PRODUCER,
            event_type="ProductStatusChanged",
            aggregate_type="PRODUCT",
            aggregate_id=product.id,
            payload={"product_id": str(product.id), "from": previous, "to": body.status, "reason": body.reason},
            actor_id=admin.user_id,
            actor_role="ADMIN",
        )
        await _audit(
            session, admin, "PRODUCT_STATUS_CHANGED", "PRODUCT", product.id, **{"from": previous, "to": body.status}
        )
    await session.commit()
    await session.refresh(product)
    return await _admin_product(session, product)


@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_product(
    product_id: UUID,
    version: int = Query(...),
    admin: Principal = Depends(admin_only),
    session: AsyncSession = Depends(get_session),
) -> None:
    """PR-22 — soft-delete a product that was never published."""
    product = await service.get_product(session, product_id, lock=True)
    service.check_version(product.version, version)
    published = await session.scalar(
        select(func.count())
        .select_from(ProductVersion)
        .where(ProductVersion.product_id == product.id, ProductVersion.published_at.is_not(None))
    )
    if published:
        raise conflict(
            "PRODUCT_HAS_PUBLISHED_VERSION", "Published products cannot be deleted; deactivate them instead."
        )
    product.deleted_at = datetime.now(UTC)
    service.bump(product)
    await _audit(session, admin, "PRODUCT_DELETED", "PRODUCT", product.id, code=product.code)
    await session.commit()


# ---- admin: versions ----------------------------------------------------------------------------
@router.post("/{product_id}/versions", status_code=status.HTTP_201_CREATED)
async def create_draft(
    product_id: UUID,
    body: NewDraftRequest,
    key: UUID = Depends(idempotency_key_header),
    admin: Principal = Depends(admin_only),
    session: AsyncSession = Depends(get_session),
) -> Any:
    """PR-13 — new draft copied from a version (default: the published one)."""
    endpoint = f"POST /api/v1/products/{product_id}/versions"
    replay = await begin_idempotent(session, key, admin.sub, endpoint, body.model_dump(mode="json"))
    if replay:
        return replay.as_response()
    product = await service.get_product(session, product_id, lock=True)
    draft = await service.new_draft(session, product, body.copy_from_version_id, admin.user_id)
    await _audit(
        session,
        admin,
        "PRODUCT_VERSION_CREATED",
        "PRODUCT_VERSION",
        draft.id,
        product_id=str(product.id),
        version_no=draft.version_no,
        based_on=str(draft.based_on_version_id),
    )
    response = version_admin(draft)
    await complete_idempotent(session, key, admin.sub, endpoint, 201, response)
    await session.commit()
    return JSONResponse(response, status_code=201)


async def _draft_for_edit(session: AsyncSession, product_id: UUID, version_id: UUID, expected: int) -> ProductVersion:
    version = await service.get_version(session, version_id, product_id=product_id, lock=True)
    service.ensure_draft(version)
    service.check_version(version.version, expected)
    return version


async def _finish_edit(
    session: AsyncSession, admin: Principal, version: ProductVersion, action: str, summary: dict[str, Any]
) -> dict[str, Any]:
    service.bump(version)
    await _audit(session, admin, action, "PRODUCT_VERSION", version.id, product_id=str(version.product_id), **summary)
    await session.commit()
    return version_admin(await service.get_version(session, version.id))


@router.patch("/{product_id}/versions/{version_id}")
async def update_version(
    product_id: UUID,
    version_id: UUID,
    body: VersionPatch,
    admin: Principal = Depends(admin_only),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """PR-14 — edit the draft header (term, currency, rating factors…)."""
    version = await _draft_for_edit(session, product_id, version_id, body.version)
    changed = service.patch_header(version, body)
    if not changed:
        return version_admin(version)
    return await _finish_edit(session, admin, version, "PRODUCT_VERSION_UPDATED", {"fields": changed})


@router.put("/{product_id}/versions/{version_id}/coverages")
async def put_coverages(
    product_id: UUID,
    version_id: UUID,
    body: ReplaceCoverages,
    admin: Principal = Depends(admin_only),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """PR-15 — replace the coverage list (matched by code)."""
    version = await _draft_for_edit(session, product_id, version_id, body.version)
    summary = await service.replace_coverages(session, version, body.items)
    return await _finish_edit(session, admin, version, "COVERAGES_REPLACED", summary)


@router.put("/{product_id}/versions/{version_id}/premium-rules")
async def put_premium_rules(
    product_id: UUID,
    version_id: UUID,
    body: ReplacePremiumRules,
    admin: Principal = Depends(admin_only),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """PR-16 — replace premium rules."""
    version = await _draft_for_edit(session, product_id, version_id, body.version)
    summary = await service.replace_premium_rules(session, version, body.items)
    return await _finish_edit(session, admin, version, "PREMIUM_RULES_REPLACED", summary)


@router.put("/{product_id}/versions/{version_id}/eligibility-rules")
async def put_eligibility_rules(
    product_id: UUID,
    version_id: UUID,
    body: ReplaceEligibilityRules,
    admin: Principal = Depends(admin_only),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """PR-17 — replace eligibility rules."""
    version = await _draft_for_edit(session, product_id, version_id, body.version)
    summary = await service.replace_eligibility_rules(session, version, body.items)
    return await _finish_edit(session, admin, version, "ELIGIBILITY_RULES_REPLACED", summary)


@router.put("/{product_id}/versions/{version_id}/required-documents")
async def put_required_documents(
    product_id: UUID,
    version_id: UUID,
    body: ReplaceRequiredDocuments,
    admin: Principal = Depends(admin_only),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """PR-18 — replace required documents."""
    version = await _draft_for_edit(session, product_id, version_id, body.version)
    summary = await service.replace_required_documents(session, version, body.items)
    return await _finish_edit(session, admin, version, "REQUIRED_DOCUMENTS_REPLACED", summary)


@router.post("/{product_id}/versions/{version_id}/validate", dependencies=[Depends(admin_only)])
async def validate_version(
    product_id: UUID,
    version_id: UUID,
    allow_no_documents: bool = False,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """PR-19 — publish-readiness check."""
    version = await service.get_version(session, version_id, product_id=product_id)
    issues = service.readiness_issues(version, allow_no_documents=allow_no_documents)
    if version.status != "DRAFT":
        issues.insert(0, {"code": "NOT_A_DRAFT", "message": f"Version {version.version_no} is {version.status}."})
    return {"ready_to_publish": not issues, "issues": issues}


@router.post("/{product_id}/versions/{version_id}/simulate", dependencies=[Depends(admin_only)])
async def simulate(
    product_id: UUID,
    version_id: UUID,
    body: SimulateRequest,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """PR-21 — run the engine on test inputs (draft or published); nothing stored."""

    def run(v: ProductVersion) -> dict[str, Any]:
        result = service.evaluate(v, body)
        return {
            "version_id": str(v.id),
            "version_no": v.version_no,
            "eligibility": result.eligibility,
            "premium": result.premium,
        }

    version = await service.get_version(session, version_id, product_id=product_id)
    comparison = None
    if body.compare_with_version_id:
        other = await service.get_version(session, body.compare_with_version_id, product_id=product_id)
        comparison = run(other)
    return {"result": run(version), "comparison": comparison}


@router.post("/{product_id}/versions/{version_id}/publish")
async def publish_version(
    product_id: UUID,
    version_id: UUID,
    body: PublishRequest,
    key: UUID = Depends(idempotency_key_header),
    admin: Principal = Depends(admin_only),
    session: AsyncSession = Depends(get_session),
) -> Any:
    """PR-20 — publish the draft and retire the previously published version."""
    endpoint = f"POST /api/v1/products/{product_id}/versions/{version_id}/publish"
    replay = await begin_idempotent(session, key, admin.sub, endpoint, body.model_dump(mode="json"))
    if replay:
        return replay.as_response()
    product = await service.get_product(session, product_id, lock=True)
    version = await _draft_for_edit(session, product_id, version_id, body.version)
    retired = await service.publish(
        session, product, version, body.effective_from, admin.user_id, allow_no_documents=body.allow_no_documents
    )
    await add_event(
        session,
        producer=service.PRODUCER,
        event_type="ProductVersionPublished",
        aggregate_type="PRODUCT",
        aggregate_id=product.id,
        payload={
            "product_id": str(product.id),
            "product_version_id": str(version.id),
            "version_no": version.version_no,
            "retired_version_id": str(retired.id) if retired else None,
            "effective_from": version.effective_from.isoformat() if version.effective_from else None,
        },
        actor_id=admin.user_id,
        actor_role="ADMIN",
    )
    await _audit(
        session,
        admin,
        "PRODUCT_VERSION_PUBLISHED",
        "PRODUCT_VERSION",
        version.id,
        product_id=str(product.id),
        version_no=version.version_no,
        retired_version_id=str(retired.id) if retired else None,
    )
    response = version_admin(await service.get_version(session, version.id))
    await complete_idempotent(session, key, admin.sub, endpoint, 200, response)
    await session.commit()
    return JSONResponse(response)
