"""Transactional outbox and HTTP-push dispatcher (SDD §11.5, §11.6).

``add_event`` is called inside the business transaction. ``OutboxDispatcher`` runs after commit (and in a
polling loop) and pushes each event to its configured subscribers with a service token and
``Idempotency-Key: <event_id>``.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from insurance_shared.common.errors import ApiError
from insurance_shared.common.http_client import ServiceClient
from insurance_shared.common.technical_tables import OUTBOX_EVENTS as T
from insurance_shared.logging.context import current_request_id

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 10
MAX_BACKOFF_S = 300
REQUEUE_WINDOW = timedelta(hours=48)


async def add_event(
    session: AsyncSession,
    *,
    producer: str,
    event_type: str,
    aggregate_type: str,
    aggregate_id: UUID,
    payload: dict[str, Any],
    actor_id: UUID | str | None,
    actor_role: str,
) -> UUID:
    """Record an event in the outbox (same transaction as the business change)."""
    event_id = uuid4()
    envelope = {
        "event_id": str(event_id),
        "event_type": event_type,
        "event_version": 1,
        "occurred_at": datetime.now(UTC).isoformat(),
        "producer": producer,
        "aggregate_type": aggregate_type,
        "aggregate_id": str(aggregate_id),
        "request_id": current_request_id(),
        "actor": {"id": str(actor_id) if actor_id else None, "role": actor_role},
        "payload": payload,
    }
    await session.execute(
        T.insert().values(
            id=event_id,
            event_type=event_type,
            aggregate_type=aggregate_type,
            aggregate_id=aggregate_id,
            payload=envelope,
            # clock_timestamp(), not now(): events written in one transaction must keep their order
            occurred_at=func.clock_timestamp(),
        )
    )
    return event_id


@dataclass(frozen=True)
class Subscriber:
    """Where an event is delivered: ``path`` may contain ``{field}`` placeholders from the payload."""

    name: str
    client: ServiceClient
    path: str
    body: Callable[[dict[str, Any]], dict[str, Any]] = lambda env: env["payload"]
    method: str = "POST"


class OutboxDispatcher:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        subscriptions: dict[str, list[Subscriber]],
        batch_size: int = 50,
    ) -> None:
        self.sessionmaker = sessionmaker
        self.subscriptions = subscriptions
        self.batch_size = batch_size
        self._stop = asyncio.Event()

    async def deliver_pending(self) -> int:
        """Deliver due PENDING events; returns how many reached DELIVERED."""
        delivered = 0
        async with self.sessionmaker() as session:
            rows = (
                await session.execute(
                    select(T)
                    .where(T.c.status == "PENDING", T.c.next_attempt_at <= func.now())
                    .order_by(T.c.occurred_at)
                    .limit(self.batch_size)
                    .with_for_update(skip_locked=True)
                )
            ).all()
            blocked: set[Any] = set()
            # An aggregate with an older undelivered event must wait (ordering, SDD §11.5 step 5).
            for row in rows:
                if row.aggregate_id in blocked:
                    continue
                older = await session.scalar(
                    select(func.count())
                    .select_from(T)
                    .where(
                        T.c.aggregate_id == row.aggregate_id,
                        T.c.status.in_(("PENDING", "FAILED")),
                        T.c.occurred_at < row.occurred_at,
                    )
                )
                if older:
                    blocked.add(row.aggregate_id)
                    continue
                ok, error = await self._deliver(row.payload)
                if ok:
                    delivered += 1
                    await session.execute(
                        update(T)
                        .where(T.c.id == row.id)
                        .values(status="DELIVERED", delivered_at=func.now(), last_error=None)
                    )
                else:
                    blocked.add(row.aggregate_id)
                    attempts = row.attempts + 1
                    values: dict[str, Any] = {"attempts": attempts, "last_error": (error or "")[:500]}
                    if attempts >= MAX_ATTEMPTS:
                        values["status"] = "FAILED"
                    else:
                        delay = min(2**attempts, MAX_BACKOFF_S)
                        values["next_attempt_at"] = func.now() + text(f"interval '{int(delay)} seconds'")
                    await session.execute(update(T).where(T.c.id == row.id).values(**values))
            await session.commit()
        return delivered

    async def _deliver(self, envelope: dict[str, Any]) -> tuple[bool, str | None]:
        for sub in self.subscriptions.get(envelope["event_type"], []):
            try:
                path = sub.path.format(**envelope["payload"])
                await sub.client.request(
                    sub.method, path, json=sub.body(envelope), idempotency_key=envelope["event_id"]
                )
            except ApiError as exc:
                if exc.status_code == 409:
                    continue  # consumer already in that state (SDD §11.5 step 4)
                log.warning(
                    "outbox delivery failed",
                    extra={"event_type": envelope["event_type"], "subscriber": sub.name, "code": exc.code},
                )
                return False, f"{sub.name}: {exc.code}"
        return True, None

    async def requeue_failed(self) -> int:
        """Re-queue FAILED events younger than 48 h (hourly sweeper, SDD §11.5 step 6)."""
        async with self.sessionmaker() as session:
            result = await session.execute(
                update(T)
                .where(T.c.status == "FAILED", T.c.occurred_at > func.now() - text("interval '48 hours'"))
                .values(status="PENDING", attempts=MAX_ATTEMPTS - 3, next_attempt_at=func.now())
            )
            await session.commit()
            return int(getattr(result, "rowcount", 0) or 0)

    async def purge_delivered(self, days: int) -> int:
        async with self.sessionmaker() as session:
            result = await session.execute(
                delete(T).where(
                    T.c.status == "DELIVERED", T.c.delivered_at < func.now() - text(f"interval '{int(days)} days'")
                )
            )
            await session.commit()
            return int(getattr(result, "rowcount", 0) or 0)

    async def run_forever(self, interval_s: float = 5.0) -> None:
        while not self._stop.is_set():
            try:
                await self.deliver_pending()
            except Exception:
                log.exception("outbox dispatcher iteration failed")
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=interval_s)
            except TimeoutError:
                pass

    def stop(self) -> None:
        self._stop.set()


async def outbox_counts(session: AsyncSession) -> dict[str, int]:
    """``{"pending": n, "failed": n}`` for every *-STA endpoint (SDD §11.5 step 6)."""
    rows = (
        await session.execute(
            select(T.c.status, func.count()).where(T.c.status.in_(("PENDING", "FAILED"))).group_by(T.c.status)
        )
    ).all()
    counts = {status: int(n) for status, n in rows}
    return {"pending": counts.get("PENDING", 0), "failed": counts.get("FAILED", 0)}
