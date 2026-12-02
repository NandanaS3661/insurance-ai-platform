"""Per-request context (request id, authenticated user) stored in context variables."""

from __future__ import annotations

from contextvars import ContextVar

_request_id: ContextVar[str | None] = ContextVar("request_id", default=None)
_user: ContextVar[tuple[str | None, str | None]] = ContextVar("user", default=(None, None))


def set_request_id(value: str | None) -> None:
    _request_id.set(value)


def current_request_id() -> str | None:
    return _request_id.get()


def set_user(user_id: str | None, role: str | None) -> None:
    _user.set((user_id, role))


def current_user() -> tuple[str | None, str | None]:
    """Return ``(user_id, role)`` of the authenticated caller, if any."""
    return _user.get()
