"""Idempotency-Key handling for retried POSTs (SDD §1.5.2, §1.5.5).

Usage inside a request handler (same DB transaction as the business change)::

    replay = await begin_idempotent(session, key, caller, "POST /api/v1/users", body)
    if replay:
        return replay.as_response()
    ... business logic ...
    await complete_idempotent(session, key, caller, "POST /api/v1/users", 201, response_body)
    await session.commit()

Because the reservation row is inserted in the business transaction, a concurrent duplicate request
blocks on the primary key until the first commits and then receives the stored response. If the first
transaction rolls back, the reservation disappears and a retry is processed normally.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from fastapi import Header
from fastapi.responses import JSONResponse
from sqlalchemy import and_, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from insurance_shared.common.errors import ApiError, conflict, field_error
from insurance_shared.common.technical_tables import IDEMPOTENCY_KEYS as T


def request_hash(body: Any) -> str:
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


def idempotency_key_header(idempotency_key: str | None = Header(None, alias="Idempotency-Key")) -> UUID:
    """FastAPI dependency: the header is required and must be a UUID."""
    if not idempotency_key:
        raise ApiError(
            400,
            "IDEMPOTENCY_KEY_REQUIRED",
            "The Idempotency-Key header is required.",
            [field_error("Idempotency-Key", "required")],
        )
    try:
        return UUID(idempotency_key)
    except ValueError as exc:
        raise ApiError(
            400,
            "IDEMPOTENCY_KEY_INVALID",
            "The Idempotency-Key header must be a UUID.",
            [field_error("Idempotency-Key", "must be a UUID")],
        ) from exc


@dataclass
class Replay:
    status: int
    body: Any

    def as_response(self) -> JSONResponse:
        return JSONResponse(self.body, status_code=self.status, headers={"Idempotent-Replay": "true"})


def _where(key: UUID, caller: str, endpoint: str) -> Any:
    return and_(T.c.idempotency_key == key, T.c.caller_id == caller, T.c.endpoint == endpoint)


async def begin_idempotent(session: AsyncSession, key: UUID, caller: str, endpoint: str, body: Any) -> Replay | None:
    """Reserve ``key``; return a ``Replay`` if this request was already completed."""
    digest = request_hash(body)
    # Expired keys are treated as unused.
    await session.execute(delete(T).where(_where(key, caller, endpoint), T.c.expires_at < func.now()))
    inserted = await session.execute(
        pg_insert(T)
        .values(idempotency_key=key, caller_id=caller, endpoint=endpoint, request_hash=digest)
        .on_conflict_do_nothing()
        .returning(T.c.idempotency_key)
    )
    if inserted.first() is not None:
        return None
    row = (await session.execute(select(T).where(_where(key, caller, endpoint)))).one()
    if row.request_hash != digest:
        raise conflict("IDEMPOTENCY_KEY_REUSED", "This Idempotency-Key was already used with a different request.")
    if row.response_status is None:
        raise conflict("REQUEST_IN_PROGRESS", "A request with this Idempotency-Key is still being processed.")
    return Replay(status=row.response_status, body=row.response_body)


async def complete_idempotent(
    session: AsyncSession, key: UUID, caller: str, endpoint: str, status: int, body: Any
) -> None:
    await session.execute(
        update(T)
        .where(_where(key, caller, endpoint))
        .values(response_status=status, response_body=json.loads(json.dumps(body, default=str)))
    )


async def purge_expired(session: AsyncSession) -> int:
    result = await session.execute(delete(T).where(T.c.expires_at < func.now()))
    return int(getattr(result, "rowcount", 0) or 0)
