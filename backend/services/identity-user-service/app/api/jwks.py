"""ID-07 — public signing keys."""

from typing import Any

from fastapi import APIRouter, Depends, Request

from insurance_shared.security import public_endpoint

router = APIRouter(tags=["auth"])


@router.get("/.well-known/jwks.json", dependencies=[Depends(public_endpoint)])
async def jwks(request: Request) -> dict[str, Any]:
    """Public RS256 keys used by every service to verify tokens locally."""
    keys: dict[str, Any] = request.app.state.signing_key.jwks
    return keys
