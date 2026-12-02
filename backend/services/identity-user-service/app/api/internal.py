"""Internal lookups for other services: ID-30, ID-31, ID-32 (SDD §2.8; not routed by the gateway)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app import service
from app.models import User
from app.schemas import BatchRequest
from insurance_shared.common import get_session, not_found
from insurance_shared.security import require_scope

router = APIRouter(prefix="/internal/users", tags=["internal"])


def _minimal(u: User) -> dict[str, Any]:
    # No email or address: other services only need identity, role and status (T-ID-15).
    return {
        "id": str(u.id),
        "role": u.role,
        "status": u.status,
        "full_name": u.profile.full_name,
        "deleted": u.deleted_at is not None,
    }


@router.post("/batch", dependencies=[Depends(require_scope("users.read"))])
async def batch(body: BatchRequest, session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    """ID-31 — minimal info for up to 100 ids."""
    wanted = list(dict.fromkeys(body.ids))
    users = (
        (await session.execute(select(User).options(selectinload(User.profile)).where(User.id.in_(wanted))))
        .scalars()
        .all()
    )
    found = {u.id: u for u in users}
    return {
        "items": [_minimal(found[i]) for i in wanted if i in found],
        "not_found": [str(i) for i in wanted if i not in found],
    }


@router.get("/{user_id}", dependencies=[Depends(require_scope("users.read"))])
async def get_user(user_id: UUID, session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    """ID-30 — minimal user info (deleted users are returned with ``deleted: true``)."""
    return _minimal(await service.get_user(session, user_id, include_deleted=True))


@router.get("/{user_id}/profile", dependencies=[Depends(require_scope("users.profile.read"))])
async def get_client_profile(user_id: UUID, session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    """ID-32 (DC-04) — contact profile of a CLIENT, for the Agent Service after its assignment check.

    Address lines and postal code are returned as null until decision D-15 is confirmed.
    """
    user = await service.get_user(session, user_id)
    if user.role != "CLIENT":
        raise not_found("user")
    p = user.profile
    return {
        "id": str(user.id),
        "full_name": p.full_name,
        "phone": p.phone,
        "date_of_birth": p.date_of_birth.isoformat() if p.date_of_birth else None,
        "city": p.city,
        "state": p.state,
        "country_code": p.country_code,
        "address_line1": None,
        "address_line2": None,
        "postal_code": None,
    }
