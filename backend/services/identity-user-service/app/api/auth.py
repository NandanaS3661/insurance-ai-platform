"""Authentication endpoints ID-01…ID-06 and ID-08 (SDD §2.8)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app import service
from app.api.deps import clear_refresh_cookie, client_ip, ctx, set_refresh_cookie
from app.schemas import ChangePasswordRequest, LoginRequest, RegisterRequest, ServiceTokenRequest, user_summary
from insurance_shared.common import ApiError, get_session
from insurance_shared.common.errors import error_body
from insurance_shared.security import ALL_USERS, Principal, public_endpoint, require_roles

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
internal = APIRouter(prefix="/internal/auth", tags=["internal"])


@router.post("/register", status_code=status.HTTP_201_CREATED, dependencies=[Depends(public_endpoint)])
async def register(
    body: RegisterRequest, request: Request, session: AsyncSession = Depends(get_session)
) -> dict[str, Any]:
    """ID-01 — client self-registration (role is always CLIENT)."""
    user = await service.register(session, ctx(request), body, client_ip(request))
    await session.commit()
    return {"user": user_summary(user).model_dump(mode="json")}


@router.post("/login", dependencies=[Depends(public_endpoint)])
async def login(body: LoginRequest, request: Request, session: AsyncSession = Depends(get_session)) -> JSONResponse:
    """ID-02 — returns an access token and sets the HttpOnly refresh cookie."""
    c = ctx(request)
    token, raw = await service.login(session, c, body.email, body.password, request.headers.get("user-agent"))
    response = JSONResponse(token.model_dump(mode="json"))
    set_refresh_cookie(response, c.settings, raw)
    return response


@router.post("/refresh", dependencies=[Depends(public_endpoint)])
async def refresh(request: Request, session: AsyncSession = Depends(get_session)) -> JSONResponse:
    """ID-03 — rotates the refresh cookie. Requires the CSRF header ``X-Requested-With: insurance-web``."""
    c = ctx(request)
    if request.headers.get("x-requested-with") != "insurance-web":
        raise ApiError(403, "FORBIDDEN", "Missing X-Requested-With header.")
    raw = request.cookies.get(c.settings.refresh_cookie_name)
    try:
        token, new_raw = await service.refresh(session, c, raw, request.headers.get("user-agent"))
    except ApiError as exc:
        if exc.code != "REFRESH_TOKEN_INVALID":
            raise
        # Standard error body, and the dead cookie is removed so the browser stops sending it.
        error = JSONResponse(error_body(exc.code, exc.message), status_code=401)
        clear_refresh_cookie(error, c.settings)
        return error
    response = JSONResponse(token.model_dump(mode="json"))
    set_refresh_cookie(response, c.settings, new_raw)
    return response


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    principal: Principal = Depends(require_roles(*ALL_USERS, allow_password_change=True)),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """ID-04 — revokes the current session and clears the cookie."""
    c = ctx(request)
    await service.logout(
        session, principal.user_id, principal.role, request.cookies.get(c.settings.refresh_cookie_name)
    )
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_refresh_cookie(response, c.settings)
    return response


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
async def logout_all(
    request: Request,
    principal: Principal = Depends(require_roles(*ALL_USERS)),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """ID-05 — revokes every session of the caller."""
    await service.logout_all(session, principal.user_id, principal.role)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_refresh_cookie(response, ctx(request).settings)
    return response


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(
    body: ChangePasswordRequest,
    request: Request,
    principal: Principal = Depends(require_roles(*ALL_USERS, allow_password_change=True)),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """ID-06 — all sessions are revoked; the user logs in again with the new password."""
    await service.change_password(session, principal.user_id, body.current_password, body.new_password)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_refresh_cookie(response, ctx(request).settings)
    return response


@internal.post("/service-token", dependencies=[Depends(public_endpoint)])
async def service_token(body: ServiceTokenRequest, request: Request) -> dict[str, Any]:
    """ID-08 — client-credentials token for service-to-service calls (not routed by the gateway)."""
    c = ctx(request)
    token, scopes = service.service_token(c, body.client_id, body.client_secret, body.scopes)
    return {
        "access_token": token,
        "token_type": "Bearer",
        "expires_in": c.settings.service_token_ttl_s,
        "scope": " ".join(scopes),
    }
