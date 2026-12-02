"""Profile and user-management endpoints ID-10, ID-11, ID-20…ID-28, ID-STA (SDD §2.8)."""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app import service
from app.api.deps import ctx
from app.models import Profile, User
from app.schemas import (
    CreateUserRequest,
    ProfilePatch,
    StatusChangeRequest,
    user_detail,
    user_summary,
)
from insurance_shared.common import (
    ApiError,
    PageParams,
    begin_idempotent,
    complete_idempotent,
    field_error,
    get_session,
    idempotency_key_header,
    outbox_counts,
    page_params,
    page_response,
    paginate,
    parse_sort,
    record_audit,
)
from insurance_shared.security import ALL_USERS, Principal, require_roles

router = APIRouter(prefix="/api/v1", tags=["users"])
admin_only = require_roles("ADMIN")


# ---- own profile -----------------------------------------------------------------------------
@router.get("/users/me")
async def me(
    principal: Principal = Depends(require_roles(*ALL_USERS, allow_password_change=True)),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """ID-10 — own account and profile."""
    return user_detail(await service.get_user(session, principal.user_id)).model_dump(mode="json")


@router.patch("/users/me")
async def update_me(
    body: dict[str, Any],
    principal: Principal = Depends(require_roles(*ALL_USERS)),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """ID-11 — edit own profile. Email and role cannot be changed here."""
    forbidden_fields = sorted({"email", "role", "status"} & body.keys())
    if forbidden_fields:
        raise ApiError(
            422,
            "VALIDATION_FAILED",
            "One or more fields are invalid.",
            [field_error(f, "cannot be changed here") for f in forbidden_fields],
        )
    patch = ProfilePatch.model_validate(body)
    user = await service.get_user(session, principal.user_id, lock=True)
    service.check_version(user, patch.version)
    changed = service.apply_profile(user, patch)
    if changed:
        await record_audit(
            session,
            actor_id=user.id,
            actor_role=user.role,
            action="USER_UPDATED",
            entity_type="USER",
            entity_id=user.id,
            metadata={"fields": changed},
        )
    await session.commit()
    await session.refresh(user)
    return user_detail(user).model_dump(mode="json")


# ---- admin: users ----------------------------------------------------------------------------
@router.get("/users", dependencies=[Depends(admin_only)])
async def list_users(
    role: Literal["CLIENT", "AGENT", "ADMIN"] | None = None,
    status_: Literal["ACTIVE", "LOCKED", "DISABLED"] | None = Query(None, alias="status"),
    q: str | None = Query(None, min_length=2, max_length=100),
    include_deleted: bool = False,
    sort: str | None = None,
    params: PageParams = Depends(page_params),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """ID-20 — list and search users."""
    stmt = select(User).join(Profile).options(selectinload(User.profile))
    if not include_deleted:
        stmt = stmt.where(User.deleted_at.is_(None))
    if role:
        stmt = stmt.where(User.role == role)
    if status_:
        stmt = stmt.where(User.status == status_)
    if q:
        stmt = stmt.where(service.search_clause(q))
    allowed = {
        "created_at": User.created_at,
        "email": User.email,
        "full_name": Profile.full_name,
        "last_login_at": User.last_login_at,
    }
    stmt = stmt.order_by(*parse_sort(sort, allowed, "-created_at"), User.id)
    users, total = await paginate(session, stmt, params)
    return page_response([user_summary(u).model_dump(mode="json") for u in users], params, total)


@router.post("/users", status_code=status.HTTP_201_CREATED)
async def create_user(
    body: CreateUserRequest,
    request: Request,
    key: UUID = Depends(idempotency_key_header),
    principal: Principal = Depends(admin_only),
    session: AsyncSession = Depends(get_session),
) -> Any:
    """ID-21 — create a user with a temporary password (shown once)."""
    endpoint = "POST /api/v1/users"
    replay = await service_replay(session, key, principal, endpoint, body.model_dump(mode="json"))
    if replay is not None:
        return replay
    user, temp = await service.create_user(session, ctx(request), principal.user_id, body)
    detail = user_detail(user).model_dump(mode="json")
    # The temporary password is never persisted: a replay returns null (IA-11).
    await complete_idempotent(
        session,
        key,
        principal.sub,
        endpoint,
        201,
        {"user": detail, "temporary_password": None, "temporary_password_shown": True},
    )
    await session.commit()
    return JSONResponse({"user": detail, "temporary_password": temp}, status_code=201)


async def service_replay(
    session: AsyncSession, key: UUID, principal: Principal, endpoint: str, body: Any
) -> JSONResponse | None:
    replay = await begin_idempotent(session, key, principal.sub, endpoint, body)
    return replay.as_response() if replay else None


@router.get("/users/stats", dependencies=[Depends(admin_only)])
async def user_stats(session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    """ID-STA — counts by role/status and registrations per day."""
    return {**(await service.stats(session)), "outbox": await outbox_counts(session)}


@router.get("/users/{user_id}", dependencies=[Depends(admin_only)])
async def get_user(user_id: UUID, session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    """ID-22 — user detail (soft-deleted users included for history)."""
    return user_detail(await service.get_user(session, user_id, include_deleted=True)).model_dump(mode="json")


@router.patch("/users/{user_id}")
async def update_user(
    user_id: UUID,
    body: ProfilePatch,
    principal: Principal = Depends(admin_only),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """ID-23 — admin edits a user's profile."""
    user = await service.get_user(session, user_id, lock=True)
    service.check_version(user, body.version)
    changed = service.apply_profile(user, body)
    if changed:
        await record_audit(
            session,
            actor_id=principal.user_id,
            actor_role="ADMIN",
            action="USER_UPDATED",
            entity_type="USER",
            entity_id=user.id,
            metadata={"fields": changed},
        )
    await session.commit()
    await session.refresh(user)
    return user_detail(user).model_dump(mode="json")


@router.post("/users/{user_id}/status")
async def change_status(
    user_id: UUID,
    body: StatusChangeRequest,
    principal: Principal = Depends(admin_only),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """ID-24 — enable or disable (disabling revokes all sessions)."""
    user = await service.get_user(session, user_id, lock=True)
    service.check_version(user, body.version)
    await service.change_status(session, principal.user_id, user, body.status, body.reason)
    await session.commit()
    await session.refresh(user)
    return user_detail(user).model_dump(mode="json")


@router.post("/users/{user_id}/unlock")
async def unlock(
    user_id: UUID, principal: Principal = Depends(admin_only), session: AsyncSession = Depends(get_session)
) -> dict[str, Any]:
    """ID-25 — clear a lockout."""
    user = await service.get_user(session, user_id, lock=True)
    if user.status == "LOCKED":
        user.status = "ACTIVE"
    user.failed_login_count, user.locked_until = 0, None
    user.version += 1
    await record_audit(
        session,
        actor_id=principal.user_id,
        actor_role="ADMIN",
        action="USER_UNLOCKED",
        entity_type="USER",
        entity_id=user.id,
    )
    await session.commit()
    await session.refresh(user)
    return user_detail(user).model_dump(mode="json")


@router.post("/users/{user_id}/reset-password")
async def reset_password(
    user_id: UUID, principal: Principal = Depends(admin_only), session: AsyncSession = Depends(get_session)
) -> dict[str, Any]:
    """ID-26 — new temporary password; the user must change it at next login."""
    from app import security

    user = await service.get_user(session, user_id, lock=True)
    if user.id == principal.user_id:
        raise ApiError(409, "CANNOT_CHANGE_OWN_STATUS", "Use 'Change password' for your own account.")
    temp = security.generate_temporary_password()
    user.password_hash = security.hash_password(temp)
    user.must_change_password = True
    user.password_changed_at = service.now()
    user.version += 1
    await service.revoke_user_tokens(session, user.id, "PASSWORD_CHANGED")
    await record_audit(
        session,
        actor_id=principal.user_id,
        actor_role="ADMIN",
        action="PASSWORD_RESET",
        entity_type="USER",
        entity_id=user.id,
    )
    await session.commit()
    return {"temporary_password": temp}


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(
    user_id: UUID,
    version: int = Query(ge=1),
    principal: Principal = Depends(admin_only),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """ID-27 — soft delete; the email becomes available for a new registration."""
    user = await service.get_user(session, user_id, lock=True)
    service.check_version(user, version)
    await service.guard_admin_target(session, principal.user_id, user, removing=True)
    user.deleted_at = service.now()
    user.version += 1
    await service.revoke_user_tokens(session, user.id, "USER_DISABLED")
    await record_audit(
        session,
        actor_id=principal.user_id,
        actor_role="ADMIN",
        action="USER_DELETED",
        entity_type="USER",
        entity_id=user.id,
    )
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/roles", dependencies=[Depends(admin_only)])
async def roles() -> dict[str, Any]:
    """ID-28 — read-only role and permission catalogue (roles are fixed in code, D-19)."""
    return {"items": service.ROLE_CATALOGUE}
