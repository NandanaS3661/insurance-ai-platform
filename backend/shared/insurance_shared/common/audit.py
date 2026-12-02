"""Audit event recording (SDD §12.8). Written in the same transaction as the business change."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncSession

from insurance_shared.common.technical_tables import AUDIT_EVENTS
from insurance_shared.logging.context import current_request_id
from insurance_shared.logging.redaction import scrub_mapping


def _uuid_or_none(value: str | None) -> UUID | None:
    if not value:
        return None
    try:
        return UUID(value)
    except ValueError:
        return None


async def record_audit(
    session: AsyncSession,
    *,
    actor_id: UUID | str | None,
    actor_role: str,
    action: str,
    entity_type: str,
    entity_id: UUID | str | None = None,
    outcome: str = "SUCCESS",
    metadata: dict[str, Any] | None = None,
) -> None:
    """Insert one audit row. Sensitive keys are dropped from ``metadata``."""
    await session.execute(
        insert(AUDIT_EVENTS).values(
            actor_id=_uuid_or_none(str(actor_id)) if actor_id else None,
            actor_role=actor_role,
            action=action,
            entity_type=entity_type,
            entity_id=_uuid_or_none(str(entity_id)) if entity_id else None,
            request_id=_uuid_or_none(current_request_id()),
            outcome=outcome,
            metadata=scrub_mapping(metadata or {}),
        )
    )
