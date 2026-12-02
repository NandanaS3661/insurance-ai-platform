"""Service-to-service endpoints PR-30…PR-34 (SDD §3.10). Reachable only inside the backend network."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app import service
from app.api.quotes import quote_response
from app.models import Product, ProductVersion
from app.schemas import AcceptQuoteRequest, EligibilityRequest, InternalQuoteRequest, quote_json, version_public
from insurance_shared.common import (
    begin_idempotent,
    complete_idempotent,
    get_session,
    idempotency_key_header,
    not_found,
    record_audit,
)
from insurance_shared.security import Principal, require_scope

router = APIRouter(prefix="/internal", tags=["internal"])
quote_scope = require_scope("products.quote")
read_scope = require_scope("products.read")


def snapshot(product: Product, version: ProductVersion) -> dict[str, Any]:
    """PR-32/PR-34 shape: the customer-visible version plus product identity (never the rules)."""
    return {
        **version_public(version),
        "product": {
            "id": str(product.id),
            "code": product.code,
            "name": product.name,
            "line": product.line,
            "status": product.status,
        },
    }


@router.post("/quotes", status_code=status.HTTP_201_CREATED)
async def internal_quote(
    body: InternalQuoteRequest,
    key: UUID = Depends(idempotency_key_header),
    caller: Principal = Depends(quote_scope),
    session: AsyncSession = Depends(get_session),
) -> Any:
    """PR-30 — quote on the current published version for an application or renewal."""
    endpoint = "POST /internal/quotes"
    replay = await begin_idempotent(session, key, caller.sub, endpoint, body.model_dump(mode="json"))
    if replay:
        return replay.as_response()
    product, version = await service.sellable(session, body.product_id)
    result = service.evaluate(version, body)
    quote = await service.store_quote(
        session,
        product=product,
        version=version,
        result=result,
        purpose=body.purpose,
        client_id=body.client_id,
        requested_by=body.requested_by,
        requested_by_role=body.requested_by_role,
    )
    await record_audit(
        session,
        actor_id=body.requested_by,
        actor_role=body.requested_by_role,
        action="QUOTE_CREATED",
        entity_type="QUOTE",
        entity_id=quote.id,
        metadata={"quote_number": quote.quote_number, "purpose": body.purpose, "caller": caller.sub},
    )
    response = quote_json(quote, version.version_no)
    await complete_idempotent(session, key, caller.sub, endpoint, 201, response)
    await session.commit()
    return JSONResponse(response, status_code=201)


@router.post("/quotes/{quote_id}/accept")
async def accept_quote(
    quote_id: UUID,
    body: AcceptQuoteRequest,
    caller: Principal = Depends(quote_scope),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """PR-31 — bind a quote to one application/renewal (repeating the same binding returns 200)."""
    quote, newly_accepted = await service.accept_quote(session, quote_id, body.reference_type, body.reference_id)
    if newly_accepted:
        await record_audit(
            session,
            actor_id=None,
            actor_role="SERVICE",
            action="QUOTE_ACCEPTED",
            entity_type="QUOTE",
            entity_id=quote.id,
            metadata={
                "reference_type": body.reference_type,
                "reference_id": str(body.reference_id),
                "caller": caller.sub,
            },
        )
    await session.commit()
    return await quote_response(session, quote)


@router.get("/product-versions/{version_id}", dependencies=[Depends(read_scope)])
async def version_snapshot(version_id: UUID, session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    """PR-32 — full version snapshot (no rules), any status."""
    version = await service.get_version(session, version_id)
    product = await service.get_product(session, version.product_id, include_deleted=True)
    return snapshot(product, version)


@router.get("/products/{product_id}", dependencies=[Depends(read_scope)])
async def product_snapshot(product_id: UUID, session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    """PR-34 — product status plus its current published version; inactive products are returned as such."""
    product = await service.get_product(session, product_id)
    version = await service.current_version(session, product)
    if version is None:
        raise not_found("product")
    return snapshot(product, version)


@router.post("/products/{product_id}/eligibility-check", dependencies=[Depends(read_scope)])
async def internal_eligibility(
    product_id: UUID, body: EligibilityRequest, session: AsyncSession = Depends(get_session)
) -> dict[str, Any]:
    """PR-33 — eligibility in service mode (the caller decides what to do with inactive products)."""
    product = await service.get_product(session, product_id)
    version = await service.current_version(session, product)
    if version is None:
        raise not_found("product")
    result = service.evaluate_eligibility(version, body)
    return {
        **result,
        "product_status": product.status,
        "product_version_id": str(version.id),
        "evaluated_at": datetime.now(UTC).isoformat(),
    }
