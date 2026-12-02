"""Builds a FastAPI app with the platform conventions applied."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from typing import Any

from fastapi import APIRouter, FastAPI

from insurance_shared.common.audit_api import install_access_denied_audit
from insurance_shared.common.config import ServiceSettings
from insurance_shared.common.db import Database
from insurance_shared.common.errors import install_error_handlers
from insurance_shared.common.health import ReadinessCheck, database_check, health_router, jwks_check
from insurance_shared.common.middleware import RequestContextMiddleware
from insurance_shared.logging.setup import configure_logging
from insurance_shared.security.jwt import JwtVerifier

Hook = Callable[[FastAPI], Awaitable[None]]


def create_service_app(
    settings: ServiceSettings,
    *,
    title: str,
    version: str = "1.0.0",
    routers: Sequence[APIRouter] = (),
    extra_checks: dict[str, ReadinessCheck] | None = None,
    on_startup: Sequence[Hook] = (),
    on_shutdown: Sequence[Hook] = (),
    jwt_verifier: JwtVerifier | None = None,
    require_jwks: bool = True,
    database: Database | None = None,
) -> FastAPI:
    configure_logging(settings.service_name, settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.db = database or Database(settings.database_url, settings.db_pool_size)
        app.state.jwt_verifier = jwt_verifier or JwtVerifier(
            settings.jwt_issuer, settings.jwt_audience, jwks_url=settings.jwks_url
        )
        refresh_task = None
        if app.state.jwt_verifier.jwks_url:
            # Load keys without blocking start-up; readiness reports until loaded (SDD §11.2).
            refresh_task = asyncio.create_task(_load_jwks(app.state.jwt_verifier))
        for hook in on_startup:
            await hook(app)
        try:
            yield
        finally:
            for hook in on_shutdown:
                await hook(app)
            if refresh_task:
                refresh_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await refresh_task
            await app.state.db.dispose()

    app = FastAPI(title=title, version=version, lifespan=lifespan)
    app.state.settings = settings
    app.add_middleware(RequestContextMiddleware)
    install_error_handlers(app)
    install_access_denied_audit(app)

    checks: dict[str, ReadinessCheck] = {"database": database_check}
    if require_jwks:
        checks["jwks"] = jwks_check
    checks.update(extra_checks or {})
    app.include_router(health_router(settings.service_name, checks))
    for router in routers:
        app.include_router(router)
    return app


async def _load_jwks(verifier: JwtVerifier) -> None:
    delay = 1.0
    while True:
        await verifier.refresh(force=not verifier.ready)
        await asyncio.sleep(delay if not verifier.ready else verifier.refresh_interval_s)
        delay = min(delay * 2, 30.0)


def _iter_api_routes(routes: Sequence[Any], prefix: str = "", inherited: Sequence[Any] = ()) -> Any:
    """Yield ``(full_path, route, inherited_dependencies)`` for every APIRoute, including included routers."""
    from fastapi.routing import APIRoute

    for route in routes:
        if isinstance(route, APIRoute):
            yield prefix + route.path, route, list(inherited)
        elif hasattr(route, "original_router"):  # FastAPI >= 0.16x lazily included router
            ctx = getattr(route, "include_context", None)
            yield from _iter_api_routes(
                route.original_router.routes,
                prefix + (getattr(ctx, "prefix", "") or ""),
                [*inherited, *(getattr(ctx, "dependencies", None) or [])],
            )
        elif hasattr(route, "routes"):  # mounted sub-applications / routers
            yield from _iter_api_routes(route.routes, prefix + getattr(route, "path", ""), inherited)


def route_auth_report(app: FastAPI) -> list[dict[str, Any]]:
    """List routes without an auth marker dependency (used by each service's 'every route is protected' test)."""
    from insurance_shared.security.deps import AUTH_MARKER

    missing = []
    for path, route, inherited in _iter_api_routes(app.routes):
        calls = [getattr(d, "dependency", None) for d in inherited]
        stack = list(route.dependant.dependencies)
        while stack:
            dep = stack.pop()
            calls.append(dep.call)
            stack.extend(dep.dependencies)
        if not any(c is not None and hasattr(c, AUTH_MARKER) for c in calls):
            missing.append({"path": path, "methods": sorted(route.methods or [])})
    return missing
