"""Client-credentials service tokens with caching (SDD §12.2)."""

from __future__ import annotations

import asyncio
import time

import httpx

from insurance_shared.common.errors import ApiError


class ServiceTokenProvider:
    def __init__(
        self,
        token_url: str,
        client_id: str,
        client_secret: str,
        scopes: list[str],
        timeout_s: float = 3.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.token_url = token_url
        self.client_id = client_id
        self.client_secret = client_secret
        self.scopes = scopes
        self.timeout_s = timeout_s
        self._transport = transport
        self._token: str | None = None
        self._expires_at = 0.0
        self._lock = asyncio.Lock()

    async def get_token(self) -> str:
        async with self._lock:
            if self._token and time.monotonic() < self._expires_at - 30:
                return self._token
            try:
                async with httpx.AsyncClient(timeout=self.timeout_s, transport=self._transport) as client:
                    resp = await client.post(
                        self.token_url,
                        json={"client_id": self.client_id, "client_secret": self.client_secret, "scopes": self.scopes},
                    )
            except httpx.HTTPError as exc:
                raise ApiError(503, "DOWNSTREAM_UNAVAILABLE", "Identity service is unavailable.") from exc
            if resp.status_code != 200:
                raise ApiError(502, "DOWNSTREAM_ERROR", "Could not obtain a service token.")
            data = resp.json()
            self._token = str(data["access_token"])
            self._expires_at = time.monotonic() + float(data.get("expires_in", 300))
            return self._token

    def invalidate(self) -> None:
        self._token = None
