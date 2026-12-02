"""Local RS256 JWT verification with a JWKS cache (SDD §1.5.4, §12.1)."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

import httpx
import jwt
from jwt import PyJWK

from insurance_shared.common.errors import ApiError, unauthenticated

log = logging.getLogger(__name__)

ALGORITHM = "RS256"


@dataclass(frozen=True)
class Principal:
    """The authenticated caller."""

    sub: str
    role: str
    jti: str | None = None
    scopes: frozenset[str] = field(default_factory=frozenset)
    token: str = field(default="", repr=False)
    password_change_required: bool = False

    @property
    def is_service(self) -> bool:
        return self.role == "SERVICE"

    @property
    def user_id(self) -> UUID:
        return UUID(self.sub)


class JwtVerifier:
    """Verifies access and service tokens issued by the Identity service.

    Keys come from the JWKS endpoint (refreshed every ``refresh_interval_s``, and on an unknown ``kid`` at
    most once per 30 s) or from a static JWKS dict (tests, Identity itself).
    """

    def __init__(
        self,
        issuer: str,
        audience: str,
        jwks_url: str | None = None,
        static_jwks: dict[str, Any] | None = None,
        refresh_interval_s: int = 600,
        http_timeout_s: float = 3.0,
    ) -> None:
        self.issuer = issuer
        self.audience = audience
        self.jwks_url = jwks_url
        self.refresh_interval_s = refresh_interval_s
        self.http_timeout_s = http_timeout_s
        self._keys: dict[str, PyJWK] = {}
        self._loaded_at = 0.0
        self._last_forced = 0.0
        self._lock = asyncio.Lock()
        if static_jwks:
            self._set_keys(static_jwks)

    @property
    def ready(self) -> bool:
        return bool(self._keys)

    def _set_keys(self, jwks: dict[str, Any]) -> None:
        keys: dict[str, PyJWK] = {}
        for jwk in jwks.get("keys", []):
            if jwk.get("kty") != "RSA" or not jwk.get("kid"):
                continue
            keys[jwk["kid"]] = PyJWK(jwk, algorithm=ALGORITHM)
        if keys:
            self._keys = keys
            self._loaded_at = time.monotonic()

    def set_static_jwks(self, jwks: dict[str, Any]) -> None:
        self._set_keys(jwks)

    async def refresh(self, force: bool = False) -> None:
        if not self.jwks_url:
            return
        async with self._lock:
            fresh = time.monotonic() - self._loaded_at < self.refresh_interval_s
            if self._keys and fresh and not force:
                return
            try:
                async with httpx.AsyncClient(timeout=self.http_timeout_s) as client:
                    resp = await client.get(self.jwks_url)
                    resp.raise_for_status()
                    self._set_keys(resp.json())
            except (httpx.HTTPError, ValueError) as exc:
                # Keep the last good keys (SDD §11.2)
                log.warning("JWKS refresh failed: %s", exc.__class__.__name__)

    async def _key_for(self, kid: str | None) -> PyJWK:
        if not kid:
            raise unauthenticated("UNAUTHENTICATED", "Token is missing a key id.")
        await self.refresh()
        key = self._keys.get(kid)
        if key is None and time.monotonic() - self._last_forced > 30:
            self._last_forced = time.monotonic()
            await self.refresh(force=True)
            key = self._keys.get(kid)
        if key is None:
            raise unauthenticated("UNAUTHENTICATED", "Token signed with an unknown key.")
        return key

    async def verify(self, token: str) -> Principal:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as exc:
            raise unauthenticated("UNAUTHENTICATED", "Malformed token.") from exc
        if header.get("alg") != ALGORITHM:
            raise unauthenticated("UNAUTHENTICATED", "Unsupported token algorithm.")
        key = await self._key_for(header.get("kid"))
        try:
            claims = jwt.decode(
                token,
                key.key,
                algorithms=[ALGORITHM],
                audience=self.audience,
                issuer=self.issuer,
                options={"require": ["exp", "iat", "iss", "aud", "sub"]},
            )
        except jwt.ExpiredSignatureError as exc:
            raise ApiError(
                401, "TOKEN_EXPIRED", "The access token has expired.", headers={"WWW-Authenticate": "Bearer"}
            ) from exc
        except jwt.PyJWTError as exc:
            raise unauthenticated("UNAUTHENTICATED", "Invalid token.") from exc

        typ = claims.get("typ")
        role = claims.get("role")
        if typ == "access" and role in {"CLIENT", "AGENT", "ADMIN"}:
            try:
                UUID(str(claims["sub"]))
            except ValueError as exc:
                raise unauthenticated("UNAUTHENTICATED", "Invalid subject.") from exc
            return Principal(
                sub=str(claims["sub"]),
                role=role,
                jti=claims.get("jti"),
                token=token,
                password_change_required=bool(claims.get("pwd_change")),
            )
        if typ == "service" and role == "SERVICE":
            scope = str(claims.get("scope", ""))
            return Principal(
                sub=str(claims["sub"]),
                role="SERVICE",
                jti=claims.get("jti"),
                scopes=frozenset(s for s in scope.split() if s),
                token=token,
            )
        raise unauthenticated("UNAUTHENTICATED", "Invalid token type.")
