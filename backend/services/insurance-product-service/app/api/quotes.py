"""Stored quotations for users: PR-06, PR-07, PR-08 (SDD §3.10)."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import service
from app.models import Quote
from app.schemas import QuoteRequest, quote_json
from insurance_shared.common import (
    PageParams,
    begin_idempotent,
    complete_idempotent,
    get_session,
    idempotency_key_header,
    not_found,
    page_params,
    page_response,
    paginate,
    parse_sort,
    record_audit,
)
from insurance_shared.security import Principal, require_roles

router = APIRouter(prefix="/api/v1/quotes", tags=["quotes"])


async def quote_response(session: AsyncSession, quote: Quote) -> dict[str, Any]:
    headers = await service.headers_by_id(session, {quote.product_version_id})
    return quote_json(quote, headers[quote.product_version_id].version_no)


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_quote(
    body: QuoteRequest,
    key: UUID = Depends(idempotency_key_header),
    principal: Principal = Depends(require_roles("CLIENT", "AGENT", "ADMIN")),
    session: AsyncSession = Depends(get_session),
) -> Any:
    """PR-06 — calculate and store a quote. Clients quote for themselves; agents/admins get illustrative quotes."""
    endpoint = "POST /api/v1/quotes"
    replay = await begin_idempotent(session, key, principal.sub, endpoint, body.model_dump(mode="json"))
    if replay:
        return replay.as_response()
    product, version = await service.sellable(session, body.product_id)
    result = service.evaluate(version, body)
    quote = await service.store_quote(
        session,
        product=product,
        version=version,
        result=result,
        purpose="ESTIMATE",
        client_id=principal.user_id if principal.role == "CLIENT" else None,
        requested_by=principal.user_id,
        requested_by_role=principal.role,
    )
    await record_audit(
        session,
        actor_id=principal.user_id,
        actor_role=principal.role,
        action="QUOTE_CREATED",
        entity_type="QUOTE",
        entity_id=quote.id,
        metadata={"quote_number": quote.quote_number, "product_id": str(product.id), "purpose": "ESTIMATE"},
    )
    response = quote_json(quote, version.version_no)
    await complete_idempotent(session, key, principal.sub, endpoint, 201, response)
    await session.commit()
    return JSONResponse(response, status_code=201)


def _visible_to(principal: Principal) -> Any:
    if principal.role == "ADMIN":
        return None
    if principal.role == "CLIENT":
        return or_(Quote.client_id == principal.user_id, Quote.requested_by == principal.user_id)
    return Quote.requested_by == principal.user_id


@router.get("")
async def list_quotes(
    product_id: UUID | None = None,
    purpose: Literal["ESTIMATE", "APPLICATION", "RENEWAL"] | None = None,
    effective_status: Literal["ISSUED", "EXPIRED", "ACCEPTED"] | None = None,
    from_: date | None = Query(None, alias="from"),
    to: date | None = None,
    sort: str | None = None,
    params: PageParams = Depends(page_params),
    principal: Principal = Depends(require_roles("CLIENT", "ADMIN")),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """PR-08 — clients see their own quotes; admins see all."""
    stmt = select(Quote)
    visible = _visible_to(principal)
    if visible is not None:
        stmt = stmt.where(visible)
    if product_id:
        stmt = stmt.where(Quote.product_id == product_id)
    if purpose:
        stmt = stmt.where(Quote.purpose == purpose)
    if effective_status == "ACCEPTED":
        stmt = stmt.where(Quote.status == "ACCEPTED")
    elif effective_status == "EXPIRED":
        stmt = stmt.where(and_(Quote.status == "ISSUED", Quote.valid_until <= func.now()))
    elif effective_status == "ISSUED":
        stmt = stmt.where(and_(Quote.status == "ISSUED", Quote.valid_until > func.now()))
    if from_:
        stmt = stmt.where(Quote.created_at >= datetime.combine(from_, time.min, UTC))
    if to:
        stmt = stmt.where(Quote.created_at < datetime.combine(to + timedelta(days=1), time.min, UTC))
    allowed = {"created_at": Quote.created_at, "total_premium": Quote.total_premium}
    stmt = stmt.order_by(*parse_sort(sort, allowed, "-created_at"), Quote.id)
    quotes, total = await paginate(session, stmt, params)
    headers = await service.headers_by_id(session, {q.product_version_id for q in quotes})
    return page_response([quote_json(q, headers[q.product_version_id].version_no) for q in quotes], params, total)


@router.get("/{quote_id}")
async def get_quote(
    quote_id: UUID,
    principal: Principal = Depends(require_roles("CLIENT", "AGENT", "ADMIN")),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """PR-07 — quote detail; other users' quotes are reported as not found."""
    stmt = select(Quote).where(Quote.id == quote_id)
    visible = _visible_to(principal)
    if visible is not None:
        stmt = stmt.where(visible)
    quote = await session.scalar(stmt)
    if quote is None:
        raise not_found("quote")
    return await quote_response(session, quote)
