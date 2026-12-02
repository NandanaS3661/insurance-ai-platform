"""Identity business logic (SDD §2). Routers stay thin; every rule lives here."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app import security
from app.config import Settings
from app.keys import SigningKey
from app.models import Profile, RefreshToken, User
from app.schemas import (
    CreateUserRequest,
    ProfileFields,
    RegisterRequest,
    TokenResponse,
    session_user,
)
from insurance_shared.common import ApiError, conflict, field_error, not_found, record_audit, unprocessable
from insurance_shared.common.technical_tables import AUDIT_EVENTS

# Scopes each calling service may request (SDD §12.2)
SERVICE_SCOPES: dict[str, frozenset[str]] = {
    "agent-service": frozenset({"users.read", "users.profile.read"}),
    "application-service": frozenset({"products.read", "products.quote", "assignments.check", "assignments.write"}),
    "policy-claims-service": frozenset(
        {"applications.read", "applications.mark_policy_issued", "products.read", "products.quote", "assignments.check"}
    ),
}

ROLE_CATALOGUE = [
    {
        "role": "CLIENT",
        "description": "Customer applying for insurance",
        "permissions": [
            "products.read",
            "applications.own.write",
            "policies.own.read",
            "claims.own.write",
            "ai.assist",
        ],
    },
    {
        "role": "AGENT",
        "description": "Reviews assigned applications",
        "permissions": ["applications.assigned.review", "clients.assigned.read", "ai.assist.staff"],
    },
    {"role": "ADMIN", "description": "Manages the platform", "permissions": ["*.admin"]},
]


def now() -> datetime:
    return datetime.now(UTC)


@dataclass
class Ctx:
    settings: Settings
    key: SigningKey


# ---- lookups ---------------------------------------------------------------------------------
async def get_user(session: AsyncSession, user_id: UUID, *, include_deleted: bool = False, lock: bool = False) -> User:
    stmt = select(User).options(selectinload(User.profile)).where(User.id == user_id)
    if not include_deleted:
        stmt = stmt.where(User.deleted_at.is_(None))
    if lock:
        stmt = stmt.with_for_update(of=User)
    user = (await session.execute(stmt)).scalar_one_or_none()
    if user is None:
        raise not_found("user")
    return user


async def find_by_email(session: AsyncSession, email: str) -> User | None:
    stmt = (
        select(User)
        .options(selectinload(User.profile))
        .where(User.email == email.lower(), User.deleted_at.is_(None))
        .with_for_update(of=User)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


def check_version(user: User, version: int) -> None:
    if user.version != version:
        raise conflict(
            "VERSION_CONFLICT",
            "This record was changed by someone else. Reload and try again.",
            [field_error("version", f"current version is {user.version}")],
        )


async def _email_taken(session: AsyncSession, email: str) -> bool:
    return (await session.scalar(select(func.count()).where(User.email == email, User.deleted_at.is_(None)))) > 0  # type: ignore[operator]


# ---- tokens ----------------------------------------------------------------------------------
async def _issue_session(
    session: AsyncSession, ctx: Ctx, user: User, user_agent: str | None, family_id: UUID | None = None
) -> tuple[TokenResponse, str, RefreshToken]:
    raw, digest = security.new_refresh_token()
    token = RefreshToken(
        user_id=user.id,
        family_id=family_id or uuid4(),
        token_hash=digest,
        issued_at=now(),
        expires_at=now() + timedelta(seconds=ctx.settings.refresh_token_ttl_s),
        user_agent=(user_agent or "")[:255] or None,
    )
    session.add(token)
    await session.flush()
    access = security.issue_access_token(
        ctx.key,
        user_id=user.id,
        role=user.role,
        issuer=ctx.settings.jwt_issuer,
        audience=ctx.settings.jwt_audience,
        ttl_s=ctx.settings.access_token_ttl_s,
        pwd_change=user.must_change_password,
    )
    body = TokenResponse(access_token=access, expires_in=ctx.settings.access_token_ttl_s, user=session_user(user))
    return body, raw, token


async def revoke_user_tokens(session: AsyncSession, user_id: UUID, reason: str) -> None:
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now(), revoked_reason=reason)
    )


# ---- ID-01 register --------------------------------------------------------------------------
async def register(session: AsyncSession, ctx: Ctx, body: RegisterRequest, client_ip: str | None) -> User:
    ip_hash = security.hash_ip(client_ip, ctx.settings.ip_hash_secret)
    if ip_hash:
        recent = await session.scalar(
            select(func.count())
            .select_from(AUDIT_EVENTS)
            .where(
                AUDIT_EVENTS.c.action == "USER_REGISTERED",
                AUDIT_EVENTS.c.metadata["ip_hash"].astext == ip_hash,
                AUDIT_EVENTS.c.occurred_at > func.now() - timedelta(hours=1),
            )
        )
        if (recent or 0) >= ctx.settings.registrations_per_ip_per_hour:
            raise ApiError(
                429, "RATE_LIMITED", "Too many registrations. Try again later.", headers={"Retry-After": "3600"}
            )
    security.validate_password(body.password, body.email)
    if await _email_taken(session, body.email):
        raise conflict("EMAIL_ALREADY_REGISTERED", "This email is already registered.")
    user = User(
        email=body.email,
        password_hash=security.hash_password(body.password),
        role="CLIENT",
        status="ACTIVE",
        is_synthetic=ctx.settings.data_mode != "REAL",
    )
    user.profile = Profile(full_name=body.full_name, phone=body.phone)
    session.add(user)
    await session.flush()
    await record_audit(
        session,
        actor_id=user.id,
        actor_role="CLIENT",
        action="USER_REGISTERED",
        entity_type="USER",
        entity_id=user.id,
        metadata={"ip_hash": ip_hash} if ip_hash else {},
    )
    await session.refresh(user)
    return user


# ---- ID-02 login -----------------------------------------------------------------------------
async def login(
    session: AsyncSession, ctx: Ctx, email: str, password: str, user_agent: str | None
) -> tuple[TokenResponse, str]:
    user = await find_by_email(session, email)
    if user and user.status == "LOCKED" and user.locked_until and user.locked_until <= now():
        user.status, user.failed_login_count, user.locked_until = "ACTIVE", 0, None  # lock expired

    if user and user.status == "LOCKED":
        security.verify_password(None, password)  # keep timing uniform
        await record_audit(
            session,
            actor_id=user.id,
            actor_role="ANONYMOUS",
            action="LOGIN_FAILED",
            entity_type="USER",
            entity_id=user.id,
            outcome="DENIED",
            metadata={"reason": "LOCKED"},
        )
        await session.commit()
        until = user.locked_until.isoformat() if user.locked_until else ""
        raise ApiError(
            423, "ACCOUNT_LOCKED", "Your account is temporarily locked.", [field_error("locked_until", until)]
        )

    if not security.verify_password(user.password_hash if user else None, password) or user is None:
        if user is not None:
            user.failed_login_count += 1
            metadata: dict[str, Any] = {"reason": "BAD_PASSWORD"}
            if user.failed_login_count >= ctx.settings.max_failed_logins:
                user.status = "LOCKED"
                user.locked_until = now() + timedelta(minutes=ctx.settings.lockout_minutes)
                await record_audit(
                    session,
                    actor_id=user.id,
                    actor_role="SYSTEM",
                    action="ACCOUNT_LOCKED",
                    entity_type="USER",
                    entity_id=user.id,
                )
            await record_audit(
                session,
                actor_id=user.id,
                actor_role="ANONYMOUS",
                action="LOGIN_FAILED",
                entity_type="USER",
                entity_id=user.id,
                outcome="DENIED",
                metadata=metadata,
            )
        else:
            await record_audit(
                session,
                actor_id=None,
                actor_role="ANONYMOUS",
                action="LOGIN_FAILED",
                entity_type="USER",
                outcome="DENIED",
                metadata={"reason": "UNKNOWN_ACCOUNT"},
            )
        await session.commit()
        raise ApiError(401, "INVALID_CREDENTIALS", "Invalid email or password.")

    if user.status == "DISABLED":
        await record_audit(
            session,
            actor_id=user.id,
            actor_role="ANONYMOUS",
            action="LOGIN_FAILED",
            entity_type="USER",
            entity_id=user.id,
            outcome="DENIED",
            metadata={"reason": "DISABLED"},
        )
        await session.commit()
        raise ApiError(403, "ACCOUNT_DISABLED", "This account is disabled.")

    if security.needs_rehash(user.password_hash):
        user.password_hash = security.hash_password(password)
    user.failed_login_count, user.locked_until, user.last_login_at = 0, None, now()
    body, raw, _ = await _issue_session(session, ctx, user, user_agent)
    await record_audit(
        session, actor_id=user.id, actor_role=user.role, action="LOGIN_SUCCEEDED", entity_type="USER", entity_id=user.id
    )
    await session.commit()
    return body, raw


# ---- ID-03 refresh ---------------------------------------------------------------------------
async def refresh(
    session: AsyncSession, ctx: Ctx, raw: str | None, user_agent: str | None
) -> tuple[TokenResponse, str]:
    invalid = ApiError(401, "REFRESH_TOKEN_INVALID", "Your session has ended. Please log in again.")
    if not raw:
        raise invalid
    token = (
        await session.execute(
            select(RefreshToken).where(RefreshToken.token_hash == security.hash_refresh_token(raw)).with_for_update()
        )
    ).scalar_one_or_none()
    if token is None or token.expires_at <= now():
        raise invalid

    if token.revoked_at is not None:
        in_grace = token.revoked_reason == "ROTATED" and token.revoked_at > now() - timedelta(
            seconds=ctx.settings.refresh_reuse_grace_s
        )
        if not in_grace:
            if token.revoked_reason == "ROTATED":  # replay of an old token → revoke the whole family
                await session.execute(
                    update(RefreshToken)
                    .where(RefreshToken.family_id == token.family_id, RefreshToken.revoked_at.is_(None))
                    .values(revoked_at=now(), revoked_reason="REUSE_DETECTED")
                )
                await record_audit(
                    session,
                    actor_id=token.user_id,
                    actor_role="ANONYMOUS",
                    action="REFRESH_TOKEN_REUSE",
                    entity_type="USER",
                    entity_id=token.user_id,
                    outcome="DENIED",
                )
                await session.commit()
            raise invalid

    user = await get_user(session, token.user_id, include_deleted=True)
    if user.deleted_at is not None or user.status != "ACTIVE":
        raise invalid

    body, new_raw, new_token = await _issue_session(session, ctx, user, user_agent, family_id=token.family_id)
    if token.revoked_at is None:
        token.revoked_at, token.revoked_reason, token.replaced_by_id = now(), "ROTATED", new_token.id
    await session.commit()
    return body, new_raw


# ---- ID-04 / ID-05 logout --------------------------------------------------------------------
async def logout(session: AsyncSession, user_id: UUID, role: str, raw: str | None) -> None:
    if raw:
        await session.execute(
            update(RefreshToken)
            .where(
                RefreshToken.token_hash == security.hash_refresh_token(raw),
                RefreshToken.user_id == user_id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=now(), revoked_reason="LOGOUT")
        )
    await record_audit(
        session, actor_id=user_id, actor_role=role, action="LOGOUT", entity_type="USER", entity_id=user_id
    )
    await session.commit()


async def logout_all(session: AsyncSession, user_id: UUID, role: str) -> None:
    await revoke_user_tokens(session, user_id, "LOGOUT_ALL")
    await record_audit(
        session, actor_id=user_id, actor_role=role, action="LOGOUT_ALL", entity_type="USER", entity_id=user_id
    )
    await session.commit()


# ---- ID-06 change password -------------------------------------------------------------------
async def change_password(session: AsyncSession, user_id: UUID, current: str, new: str) -> None:
    user = await get_user(session, user_id, lock=True)
    if not security.verify_password(user.password_hash, current):
        raise ApiError(401, "INVALID_CREDENTIALS", "Current password is incorrect.")
    security.validate_password(new, user.email, field="new_password")
    if security.verify_password(user.password_hash, new):
        raise unprocessable(details=[field_error("new_password", "must differ from the current password")])
    user.password_hash = security.hash_password(new)
    user.password_changed_at = now()
    user.must_change_password = False
    user.version += 1
    await revoke_user_tokens(session, user.id, "PASSWORD_CHANGED")
    await record_audit(
        session,
        actor_id=user.id,
        actor_role=user.role,
        action="PASSWORD_CHANGED",
        entity_type="USER",
        entity_id=user.id,
    )
    await session.commit()


# ---- ID-08 service token ---------------------------------------------------------------------
def service_token(ctx: Ctx, client_id: str, client_secret: str, scopes: list[str]) -> tuple[str, list[str]]:
    secrets_by_client = {
        "agent-service": ctx.settings.agent_service_client_secret,
        "application-service": ctx.settings.application_service_client_secret,
        "policy-claims-service": ctx.settings.policy_claims_service_client_secret,
    }
    expected = secrets_by_client.get(client_id, "")
    if not security.constant_time_equals(expected, client_secret):
        raise ApiError(401, "UNAUTHENTICATED", "Invalid client credentials.")
    allowed = SERVICE_SCOPES[client_id]
    requested = set(scopes)
    if not requested <= allowed:
        raise ApiError(
            403,
            "SCOPE_NOT_ALLOWED",
            "One or more requested scopes are not allowed for this client.",
            [field_error("scopes", f"not allowed: {', '.join(sorted(requested - allowed))}")],
        )
    token = security.issue_service_token(
        ctx.key,
        client_id=client_id,
        scopes=sorted(requested),
        issuer=ctx.settings.jwt_issuer,
        audience=ctx.settings.jwt_audience,
        ttl_s=ctx.settings.service_token_ttl_s,
    )
    return token, sorted(requested)


# ---- profiles --------------------------------------------------------------------------------
def apply_profile(user: User, fields: ProfileFields) -> list[str]:
    changed = []
    for name, value in fields.model_dump(exclude_unset=True, exclude={"version"}).items():
        if name == "full_name" and value is None:
            raise unprocessable(details=[field_error("full_name", "cannot be empty")])
        if getattr(user.profile, name) != value:
            setattr(user.profile, name, value)
            changed.append(name)
    if changed:
        user.profile.version += 1
        user.version += 1
    return changed


# ---- admin -----------------------------------------------------------------------------------
async def create_user(session: AsyncSession, ctx: Ctx, admin_id: UUID, body: CreateUserRequest) -> tuple[User, str]:
    if await _email_taken(session, body.email):
        raise conflict("EMAIL_ALREADY_REGISTERED", "This email is already registered.")
    temp = security.generate_temporary_password()
    user = User(
        email=body.email,
        password_hash=security.hash_password(temp),
        role=body.role,
        status="ACTIVE",
        must_change_password=True,
        created_by=admin_id,
        is_synthetic=ctx.settings.data_mode != "REAL",
    )
    user.profile = Profile(full_name=body.full_name, phone=body.phone)
    session.add(user)
    await session.flush()
    await record_audit(
        session,
        actor_id=admin_id,
        actor_role="ADMIN",
        action="USER_CREATED",
        entity_type="USER",
        entity_id=user.id,
        metadata={"role": body.role},
    )
    await session.refresh(user)
    return user, temp


async def _other_active_admins(session: AsyncSession, excluding: UUID) -> int:
    return int(
        await session.scalar(
            select(func.count()).where(
                User.role == "ADMIN", User.status == "ACTIVE", User.deleted_at.is_(None), User.id != excluding
            )
        )
        or 0
    )


async def guard_admin_target(session: AsyncSession, admin_id: UUID, target: User, removing: bool) -> None:
    if target.id == admin_id:
        raise conflict("CANNOT_CHANGE_OWN_STATUS", "You cannot change your own account status.")
    if removing and target.role == "ADMIN" and target.status == "ACTIVE":
        if await _other_active_admins(session, target.id) == 0:
            raise conflict("LAST_ACTIVE_ADMIN", "The last active administrator cannot be disabled or deleted.")


async def change_status(session: AsyncSession, admin_id: UUID, user: User, status: str, reason: str) -> None:
    await guard_admin_target(session, admin_id, user, removing=status == "DISABLED")
    previous = user.status
    if status == "DISABLED":
        user.status = "DISABLED"
        await revoke_user_tokens(session, user.id, "USER_DISABLED")
        action = "USER_DISABLED"
    else:
        user.status, user.failed_login_count, user.locked_until = "ACTIVE", 0, None
        action = "USER_ENABLED"
    user.version += 1
    await record_audit(
        session,
        actor_id=admin_id,
        actor_role="ADMIN",
        action=action,
        entity_type="USER",
        entity_id=user.id,
        metadata={"reason": reason, "previous_status": previous},
    )


async def stats(session: AsyncSession) -> dict[str, Any]:
    alive = User.deleted_at.is_(None)
    by_role = dict((await session.execute(select(User.role, func.count()).where(alive).group_by(User.role))).all())
    by_status = dict(
        (await session.execute(select(User.status, func.count()).where(alive).group_by(User.status))).all()
    )
    day = func.date_trunc("day", User.created_at)
    regs = (
        await session.execute(
            select(day, func.count())
            .where(alive, User.created_by.is_(None), User.created_at > func.now() - timedelta(days=30))
            .group_by(day)
            .order_by(day)
        )
    ).all()
    return {
        "by_role": {r: int(by_role.get(r, 0)) for r in ("CLIENT", "AGENT", "ADMIN")},
        "by_status": {s: int(by_status.get(s, 0)) for s in ("ACTIVE", "LOCKED", "DISABLED")},
        "registrations_last_30_days": [{"date": d.date().isoformat(), "count": int(c)} for d, c in regs],
    }


def search_clause(q: str) -> Any:
    like = f"%{q.lower()}%"
    return or_(User.email.like(like), func.lower(Profile.full_name).like(like))
