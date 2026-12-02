"""FastAPI dependencies for authentication and authorization (SDD §12.3).

Every route must declare one of: ``require_roles(...)``, ``require_scope(...)`` or ``public_endpoint``.
A test in each service enforces this rule.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from fastapi import Depends, Request

from insurance_shared.common.errors import ApiError, forbidden, unauthenticated
from insurance_shared.logging.context import set_user
from insurance_shared.security.jwt import JwtVerifier, Principal

AUTH_MARKER = "__insurance_auth__"


def _bearer(request: Request) -> str | None:
    header = request.headers.get("authorization")
    if not header:
        return None
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise unauthenticated("UNAUTHENTICATED", "Use the Bearer authorization scheme.")
    return token.strip()


async def _principal(request: Request) -> Principal:
    token = _bearer(request)
    if not token:
        raise unauthenticated()
    verifier: JwtVerifier = request.app.state.jwt_verifier
    principal = await verifier.verify(token)
    set_user(principal.sub, principal.role)
    request.state.principal = principal
    return principal


async def optional_principal(request: Request) -> Principal | None:
    """For public endpoints whose response differs for logged-in users (e.g. admins see more)."""
    if not request.headers.get("authorization"):
        return None
    return await _principal(request)


def require_roles(*roles: str, allow_password_change: bool = False) -> Callable[..., Awaitable[Principal]]:
    """Require an end-user token with one of ``roles``.

    Users whose password must be changed get 403 PASSWORD_CHANGE_REQUIRED unless the endpoint opts in
    (SDD §2.8 ID-06).
    """
    allowed = frozenset(roles)

    async def dependency(principal: Principal = Depends(_principal)) -> Principal:
        if principal.is_service or principal.role not in allowed:
            raise forbidden()
        if principal.password_change_required and not allow_password_change:
            raise ApiError(403, "PASSWORD_CHANGE_REQUIRED", "You must change your password before continuing.")
        return principal

    setattr(dependency, AUTH_MARKER, ("roles", allowed))
    return dependency


def require_scope(scope: str) -> Callable[..., Awaitable[Principal]]:
    """Require a SERVICE token carrying ``scope`` (internal endpoints, SDD §12.2)."""

    async def dependency(principal: Principal = Depends(_principal)) -> Principal:
        if not principal.is_service or scope not in principal.scopes:
            raise forbidden("FORBIDDEN", "Missing required service scope.")
        return principal

    setattr(dependency, AUTH_MARKER, ("scope", scope))
    return dependency


async def public_endpoint() -> None:
    """Explicit marker for endpoints that need no authentication."""


setattr(public_endpoint, AUTH_MARKER, ("public", None))


ALL_USERS = ("CLIENT", "AGENT", "ADMIN")
