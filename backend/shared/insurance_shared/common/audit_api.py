"""Shared admin endpoints and hooks around the audit log (SDD §1.5.5 `<SVC>-AUD`, §12.8)."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from insurance_shared.common.audit import record_audit
from insurance_shared.common.db import get_session
from insurance_shared.common.errors import ApiError, error_body
from insurance_shared.common.pagination import PageParams, page_params, page_response, parse_sort
from insurance_shared.common.technical_tables import AUDIT_EVENTS as A
from insurance_shared.logging.context import current_user
from insurance_shared.security.deps import require_roles

log = logging.getLogger(__name__)


def _row(r: Any) -> dict[str, Any]:
    return {
        "id": str(r.id),
        "occurred_at": r.occurred_at.isoformat(),
        "actor_id": str(r.actor_id) if r.actor_id else None,
        "actor_role": r.actor_role,
        "action": r.action,
        "entity_type": r.entity_type,
        "entity_id": str(r.entity_id) if r.entity_id else None,
        "request_id": str(r.request_id) if r.request_id else None,
        "outcome": r.outcome,
        "metadata": r.metadata,
    }


def audit_router(prefix: str) -> APIRouter:
    """``GET {prefix}/audit-events`` — ADMIN only, filterable and paginated."""
    router = APIRouter(tags=["audit"])

    @router.get(f"{prefix}/audit-events", dependencies=[Depends(require_roles("ADMIN"))])
    async def list_audit_events(
        entity_type: str | None = None,
        entity_id: UUID | None = None,
        actor_id: UUID | None = None,
        action: str | None = None,
        outcome: str | None = None,
        date_from: datetime | None = Query(None, alias="from"),
        date_to: datetime | None = Query(None, alias="to"),
        sort: str | None = None,
        params: PageParams = Depends(page_params),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        stmt = select(A)
        if entity_type:
            stmt = stmt.where(A.c.entity_type == entity_type)
        if entity_id:
            stmt = stmt.where(A.c.entity_id == entity_id)
        if actor_id:
            stmt = stmt.where(A.c.actor_id == actor_id)
        if action:
            stmt = stmt.where(A.c.action == action)
        if outcome:
            stmt = stmt.where(A.c.outcome == outcome)
        if date_from:
            stmt = stmt.where(A.c.occurred_at >= date_from)
        if date_to:
            stmt = stmt.where(A.c.occurred_at <= date_to)
        stmt = stmt.order_by(*parse_sort(sort, {"occurred_at": A.c.occurred_at}, "-occurred_at"))
        total_rows, total = await _paginate_rows(session, stmt, params)
        return page_response([_row(r) for r in total_rows], params, total)

    return router


async def _paginate_rows(session: AsyncSession, stmt: Any, params: PageParams) -> tuple[list[Any], int]:
    from sqlalchemy import func

    total = await session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    rows = (await session.execute(stmt.limit(params.page_size).offset(params.offset))).all()
    return list(rows), int(total or 0)


def install_access_denied_audit(app: FastAPI, entity_type: str = "ENDPOINT") -> None:
    """Record ACCESS_DENIED (outcome DENIED) for every 403 response (SDD §12.8, WF-X02).

    Wraps the standard ApiError handler; failures to write the audit row never change the response.
    """

    async def handler(request: Request, exc: Exception) -> JSONResponse:
        assert isinstance(exc, ApiError)
        if exc.status_code == 403 and exc.code in {"FORBIDDEN", "NOT_ASSIGNED", "NOT_OWNER"}:
            user_id, role = current_user()
            try:
                async with request.app.state.db.sessionmaker() as session:
                    route = request.scope.get("route")
                    await record_audit(
                        session,
                        actor_id=user_id,
                        actor_role=role or "ANONYMOUS",
                        action="ACCESS_DENIED",
                        entity_type=entity_type,
                        outcome="DENIED",
                        metadata={
                            "method": request.method,
                            "path_template": getattr(route, "path", None),
                            "code": exc.code,
                        },
                    )
                    await session.commit()
            except Exception:  # pragma: no cover - audit must never break the response
                log.warning("could not record ACCESS_DENIED audit event")
        return JSONResponse(error_body(exc.code, exc.message, exc.details), exc.status_code, headers=exc.headers)

    app.add_exception_handler(ApiError, handler)
