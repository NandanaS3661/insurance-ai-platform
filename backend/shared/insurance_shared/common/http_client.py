"""HTTP client for service-to-service calls (SDD §11.2).

Adds X-Request-ID, a service token or the caller's user token, Idempotency-Key, timeouts, retries with
exponential backoff + jitter (GET, or POST with an idempotency key), a simple circuit breaker and the
standard downstream error mapping.
"""

from __future__ import annotations

import asyncio
import random
import time
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import httpx

from insurance_shared.common.errors import ApiError
from insurance_shared.logging.context import current_request_id
from insurance_shared.security.service_tokens import ServiceTokenProvider


@dataclass
class CircuitBreaker:
    threshold: int = 5
    open_seconds: float = 30.0
    failures: int = 0
    opened_at: float | None = None

    def allow(self) -> bool:
        if self.opened_at is None:
            return True
        if time.monotonic() - self.opened_at >= self.open_seconds:
            self.opened_at = None  # half-open: let one request through
            self.failures = self.threshold - 1
            return True
        return False

    def success(self) -> None:
        self.failures = 0
        self.opened_at = None

    def failure(self) -> None:
        self.failures += 1
        if self.failures >= self.threshold:
            self.opened_at = time.monotonic()


def _downstream_code(resp: httpx.Response) -> tuple[str | None, str | None, list[dict[str, Any]]]:
    try:
        err = resp.json().get("error", {})
        return err.get("code"), err.get("message"), list(err.get("details") or [])
    except (ValueError, AttributeError):
        return None, None, []


class ServiceClient:
    def __init__(
        self,
        service_name: str,
        base_url: str,
        token_provider: ServiceTokenProvider | None = None,
        timeout_s: float = 3.0,
        retries: int = 2,
        transport: httpx.AsyncBaseTransport | None = None,
        backoff_base_s: float = 0.2,
    ) -> None:
        self.service_name = service_name
        self.token_provider = token_provider
        self.timeout_s = timeout_s
        self.retries = retries
        self.backoff_base_s = backoff_base_s
        self.breaker = CircuitBreaker()
        self._client = httpx.AsyncClient(base_url=base_url, timeout=timeout_s, transport=transport)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def request(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        params: dict[str, Any] | None = None,
        idempotency_key: str | UUID | None = None,
        user_token: str | None = None,
        timeout_s: float | None = None,
        raise_for_status: bool = True,
    ) -> httpx.Response:
        """Send a request. With ``raise_for_status`` the standard error mapping applies:

        - 409/422/404 business errors → re-raised with the downstream ``code`` (pass-through)
        - 401/403 → 502 DOWNSTREAM_ERROR (misconfiguration between services)
        - timeouts → 504 DOWNSTREAM_TIMEOUT; 5xx/connection errors → 503 DOWNSTREAM_UNAVAILABLE
        """
        if not self.breaker.allow():
            raise ApiError(503, "DOWNSTREAM_UNAVAILABLE", f"{self.service_name} is unavailable.")
        retryable = method.upper() == "GET" or idempotency_key is not None
        attempts = 1 + (self.retries if retryable else 0)
        last_exc: Exception | None = None

        for attempt in range(attempts):
            headers: dict[str, str] = {}
            if rid := current_request_id():
                headers["X-Request-ID"] = rid
            if idempotency_key is not None:
                headers["Idempotency-Key"] = str(idempotency_key)
            if user_token:
                headers["Authorization"] = f"Bearer {user_token}"
            elif self.token_provider:
                headers["Authorization"] = f"Bearer {await self.token_provider.get_token()}"
            try:
                resp = await self._client.request(
                    method,
                    path,
                    json=json,
                    params=params,
                    headers=headers,
                    timeout=timeout_s or self.timeout_s,
                )
            except httpx.TimeoutException as exc:
                last_exc = exc
                self.breaker.failure()
            except httpx.TransportError as exc:
                last_exc = exc
                self.breaker.failure()
            else:
                if resp.status_code >= 500:
                    self.breaker.failure()
                    last_exc = None
                    if attempt + 1 < attempts:
                        await self._sleep(attempt)
                        continue
                    if raise_for_status:
                        raise ApiError(503, "DOWNSTREAM_UNAVAILABLE", f"{self.service_name} is unavailable.")
                    return resp
                self.breaker.success()
                if resp.status_code == 401 and self.token_provider and not user_token and attempt == 0:
                    self.token_provider.invalidate()
                    continue
                if raise_for_status and resp.status_code >= 400:
                    self._raise_mapped(resp)
                return resp
            if attempt + 1 < attempts:
                await self._sleep(attempt)

        if isinstance(last_exc, httpx.TimeoutException):
            raise ApiError(504, "DOWNSTREAM_TIMEOUT", f"{self.service_name} did not respond in time.")
        raise ApiError(503, "DOWNSTREAM_UNAVAILABLE", f"{self.service_name} is unavailable.")

    async def _sleep(self, attempt: int) -> None:
        delay = self.backoff_base_s * (2**attempt)
        await asyncio.sleep(delay + random.uniform(0, delay / 2))  # noqa: S311 - jitter, not crypto

    def _raise_mapped(self, resp: httpx.Response) -> None:
        code, message, details = _downstream_code(resp)
        if resp.status_code in (404, 409, 413, 415, 422, 429):
            raise ApiError(
                resp.status_code, code or "DOWNSTREAM_ERROR", message or "Request failed downstream.", details
            )
        raise ApiError(502, "DOWNSTREAM_ERROR", f"Unexpected response from {self.service_name}.")

    async def get_json(self, path: str, **kw: Any) -> Any:
        return (await self.request("GET", path, **kw)).json()

    async def post_json(self, path: str, json: Any = None, **kw: Any) -> Any:
        return (await self.request("POST", path, json=json, **kw)).json()
