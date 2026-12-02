"""Idempotency, audit and outbox against a real PostgreSQL 16 database."""

from __future__ import annotations

import asyncio
from uuid import uuid4

import httpx
import pytest
import respx
from sqlalchemy import select, text, update

from insurance_shared.common import (
    ApiError,
    OutboxDispatcher,
    ServiceClient,
    Subscriber,
    add_event,
    begin_idempotent,
    complete_idempotent,
    outbox_counts,
    record_audit,
)
from insurance_shared.common.db import execute_script
from insurance_shared.common.technical_tables import AUDIT_EVENTS, OUTBOX_EVENTS, append_only_sql


async def test_idempotency_replay_and_reuse(sessionmaker) -> None:  # type: ignore[no-untyped-def]
    key = uuid4()
    async with sessionmaker() as s:
        assert await begin_idempotent(s, key, "user-1", "POST /x", {"a": 1}) is None
        await complete_idempotent(s, key, "user-1", "POST /x", 201, {"id": "abc"})
        await s.commit()
    async with sessionmaker() as s:
        replay = await begin_idempotent(s, key, "user-1", "POST /x", {"a": 1})
        assert replay is not None and replay.status == 201 and replay.body == {"id": "abc"}
        with pytest.raises(ApiError) as exc:
            await begin_idempotent(s, key, "user-1", "POST /x", {"a": 2})
        assert exc.value.code == "IDEMPOTENCY_KEY_REUSED"
        # same key, different caller or endpoint = independent
        assert await begin_idempotent(s, key, "user-2", "POST /x", {"a": 1}) is None
        await s.rollback()


async def test_idempotency_rollback_frees_key(sessionmaker) -> None:  # type: ignore[no-untyped-def]
    key = uuid4()
    async with sessionmaker() as s:
        assert await begin_idempotent(s, key, "u", "POST /y", {}) is None
        await s.rollback()  # business failure
    async with sessionmaker() as s:
        assert await begin_idempotent(s, key, "u", "POST /y", {}) is None
        await s.rollback()


async def test_concurrent_duplicate_waits_and_replays(sessionmaker) -> None:  # type: ignore[no-untyped-def]
    key = uuid4()

    async def first() -> None:
        async with sessionmaker() as s:
            await begin_idempotent(s, key, "u", "POST /z", {"n": 1})
            await asyncio.sleep(0.3)
            await complete_idempotent(s, key, "u", "POST /z", 201, {"done": True})
            await s.commit()

    async def second() -> object:
        await asyncio.sleep(0.05)
        async with sessionmaker() as s:
            r = await begin_idempotent(s, key, "u", "POST /z", {"n": 1})
            await s.rollback()
            return r

    _, replay = await asyncio.gather(first(), second())
    assert replay is not None and replay.body == {"done": True}  # type: ignore[attr-defined]


async def test_audit_drops_sensitive_metadata(sessionmaker) -> None:  # type: ignore[no-untyped-def]
    entity = uuid4()
    async with sessionmaker() as s:
        await record_audit(
            s,
            actor_id=None,
            actor_role="SYSTEM",
            action="USER_CREATED",
            entity_type="USER",
            entity_id=entity,
            metadata={"role": "AGENT", "temporary_password": "x"},
        )
        await s.commit()
        row = (await s.execute(select(AUDIT_EVENTS).where(AUDIT_EVENTS.c.entity_id == entity))).one()
    assert row.metadata == {"role": "AGENT"}


async def test_append_only_revokes_update_for_app_role(pg_engine) -> None:  # type: ignore[no-untyped-def]
    role = await _scalar(pg_engine, "SELECT regexp_replace(current_database(), '_db$', '') || '_app'")
    async with pg_engine.begin() as conn:
        await conn.exec_driver_sql(f'DROP ROLE IF EXISTS "{role}"')
        await conn.exec_driver_sql(f'CREATE ROLE "{role}"')
        await conn.exec_driver_sql(f'GRANT SELECT, INSERT, UPDATE, DELETE ON audit_events TO "{role}"')
        await execute_script(conn, append_only_sql("audit_events"))
        privs = await conn.execute(
            text(
                "SELECT privilege_type FROM information_schema.role_table_grants "
                "WHERE grantee = :r AND table_name = 'audit_events' ORDER BY 1"
            ),
            {"r": role},
        )
        assert [p[0] for p in privs] == ["INSERT", "SELECT"]
        await conn.exec_driver_sql(f'REVOKE ALL ON audit_events FROM "{role}"')
        await conn.exec_driver_sql(f'DROP ROLE "{role}"')


async def _scalar(engine, sql: str):  # type: ignore[no-untyped-def]
    async with engine.connect() as conn:
        return (await conn.execute(text(sql))).scalar()


async def test_outbox_delivery_ordering_backoff_and_failure(sessionmaker) -> None:  # type: ignore[no-untyped-def]
    agg_a, agg_b = uuid4(), uuid4()
    async with sessionmaker() as s:
        await s.execute(OUTBOX_EVENTS.delete())
        e1 = await add_event(
            s,
            producer="application-service",
            event_type="ApplicationClosed",
            aggregate_type="APPLICATION",
            aggregate_id=agg_a,
            payload={"application_id": str(agg_a), "final_status": "REJECTED"},
            actor_id=None,
            actor_role="SYSTEM",
        )
        await add_event(
            s,
            producer="application-service",
            event_type="ApplicationClosed",
            aggregate_type="APPLICATION",
            aggregate_id=agg_a,
            payload={"application_id": str(agg_a), "final_status": "x"},
            actor_id=None,
            actor_role="SYSTEM",
        )
        await add_event(
            s,
            producer="application-service",
            event_type="NoSubscriberEvent",
            aggregate_type="APPLICATION",
            aggregate_id=agg_b,
            payload={},
            actor_id=None,
            actor_role="SYSTEM",
        )
        await s.commit()

    agent = ServiceClient("agent-service", "http://agent:8000", retries=0, backoff_base_s=0.001)
    subs = {
        "ApplicationClosed": [Subscriber("agent", agent, "/internal/assignments/application/{application_id}/close")]
    }
    dispatcher = OutboxDispatcher(sessionmaker, subs)

    with respx.mock:
        route = respx.post(url__regex=r"http://agent:8000/internal/assignments/application/.*/close").mock(
            return_value=httpx.Response(503)
        )
        assert await dispatcher.deliver_pending() == 1  # only the no-subscriber event
        assert route.call_count == 1  # second event of agg_a waits behind the first (ordering)
        async with sessionmaker() as s:
            first = (await s.execute(select(OUTBOX_EVENTS).where(OUTBOX_EVENTS.c.id == e1))).one()
            assert first.status == "PENDING" and first.attempts == 1 and first.last_error
            assert await outbox_counts(s) == {"pending": 2, "failed": 0}

        # Consumer recovers; make the events due now.
        route.mock(return_value=httpx.Response(200, json={}))
        async with sessionmaker() as s:
            await s.execute(update(OUTBOX_EVENTS).values(next_attempt_at=text("now()")))
            await s.commit()
        assert await dispatcher.deliver_pending() == 2  # both events of agg_a, in order
        bodies = [c.request.content for c in route.calls[-2:]]
        assert b"REJECTED" in bodies[0] and b'"x"' in bodies[1]
        assert route.calls[-1].request.headers["idempotency-key"]

    # Max attempts → FAILED, then the sweeper requeues it.
    async with sessionmaker() as s:
        await add_event(
            s,
            producer="p",
            event_type="ApplicationClosed",
            aggregate_type="APPLICATION",
            aggregate_id=uuid4(),
            payload={"application_id": str(uuid4())},
            actor_id=None,
            actor_role="SYSTEM",
        )
        await s.execute(update(OUTBOX_EVENTS).where(OUTBOX_EVENTS.c.status == "PENDING").values(attempts=9))
        await s.commit()
    with respx.mock:
        respx.post(url__regex=r".*/close").mock(return_value=httpx.Response(500))
        await dispatcher.deliver_pending()
    async with sessionmaker() as s:
        assert (await outbox_counts(s))["failed"] == 1
    assert await dispatcher.requeue_failed() == 1


async def test_outbox_conflict_counts_as_delivered(sessionmaker) -> None:  # type: ignore[no-untyped-def]
    async with sessionmaker() as s:
        await s.execute(OUTBOX_EVENTS.delete())
        await add_event(
            s,
            producer="policy-claims-service",
            event_type="PolicyIssued",
            aggregate_type="POLICY",
            aggregate_id=uuid4(),
            payload={"application_id": str(uuid4()), "policy_id": str(uuid4())},
            actor_id=None,
            actor_role="ADMIN",
        )
        await s.commit()
    app_client = ServiceClient("application-service", "http://application:8000", retries=0)
    subs = {
        "PolicyIssued": [Subscriber("application", app_client, "/internal/applications/{application_id}/policy-issued")]
    }
    with respx.mock:
        respx.post(url__regex=r".*/policy-issued").mock(
            return_value=httpx.Response(409, json={"error": {"code": "POLICY_ALREADY_LINKED"}})
        )
        assert await OutboxDispatcher(sessionmaker, subs).deliver_pending() == 1
