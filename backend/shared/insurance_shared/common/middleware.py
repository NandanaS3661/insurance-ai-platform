"""Request context and access-log middleware (SDD §1.5.6, §11.8)."""

from __future__ import annotations

import logging
import time
from uuid import UUID, uuid4

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from insurance_shared.logging.context import current_user, set_request_id, set_user

log = logging.getLogger("access")


def _valid_uuid(value: str) -> bool:
    try:
        UUID(value)
        return True
    except ValueError:
        return False


class RequestContextMiddleware:
    """Accepts or creates ``X-Request-ID``, exposes it in context and responses, and logs each request."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = {k.decode().lower(): v.decode() for k, v in scope.get("headers", [])}
        incoming = headers.get("x-request-id", "")
        request_id = incoming if _valid_uuid(incoming) else str(uuid4())
        set_request_id(request_id)
        set_user(None, None)
        start = time.perf_counter()
        status = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message.setdefault("headers", [])
                message["headers"].append((b"x-request-id", request_id.encode()))
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            route = scope.get("route")
            path_template = getattr(route, "path", None) or "unmatched"
            if not path_template.startswith("/health"):
                user_id, role = current_user()
                log.info(
                    "request",
                    extra={
                        "method": scope.get("method"),
                        "path_template": path_template,
                        "status_code": status,
                        "duration_ms": round((time.perf_counter() - start) * 1000, 1),
                        "user_id": user_id,
                        "role": role,
                    },
                )
