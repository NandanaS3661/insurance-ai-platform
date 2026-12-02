"""Liveness and readiness endpoints (SDD §11.8)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

ReadinessCheck = Callable[[Request], Awaitable[None]]


def health_router(service_name: str, checks: dict[str, ReadinessCheck]) -> APIRouter:
    from insurance_shared.security.deps import public_endpoint  # local import avoids a common<->security cycle

    router = APIRouter(tags=["health"], dependencies=[Depends(public_endpoint)])

    @router.get("/health/live")
    async def live() -> dict[str, str]:
        return {"status": "ok", "service": service_name}

    @router.get("/health/ready")
    async def ready(request: Request) -> JSONResponse:
        results: dict[str, str] = {}
        ok = True
        for name, check in checks.items():
            try:
                await check(request)
                results[name] = "ok"
            except Exception as exc:  # readiness must report, not raise
                ok = False
                results[name] = f"failed: {exc.__class__.__name__}"
        body = {"status": "ok" if ok else "unavailable", "service": service_name, "checks": results}
        return JSONResponse(body, status_code=200 if ok else 503)

    return router


async def database_check(request: Request) -> None:
    await request.app.state.db.ping()


async def jwks_check(request: Request) -> None:
    verifier = request.app.state.jwt_verifier
    if not verifier.ready:
        await verifier.refresh(force=True)
    if not verifier.ready:
        raise RuntimeError("JWKS not loaded")
