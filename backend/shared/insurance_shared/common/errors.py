"""Standard API errors and FastAPI exception handlers (SDD §1.5.3, §12.10)."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from insurance_shared.logging.context import current_request_id

log = logging.getLogger(__name__)


class ApiError(Exception):
    """An error that maps directly onto the standard error response."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: Sequence[dict[str, Any]] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = list(details or [])
        self.headers = headers


def error_body(code: str, message: str, details: Sequence[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": list(details or []),
            "request_id": current_request_id(),
        }
    }


# ---- convenience constructors -------------------------------------------------------------
def bad_request(code: str = "BAD_REQUEST", message: str = "The request is invalid.", **kw: Any) -> ApiError:
    return ApiError(400, code, message, **kw)


def unauthenticated(code: str = "UNAUTHENTICATED", message: str = "Authentication is required.") -> ApiError:
    return ApiError(401, code, message, headers={"WWW-Authenticate": "Bearer"})


def forbidden(code: str = "FORBIDDEN", message: str = "You do not have permission to do this.") -> ApiError:
    return ApiError(403, code, message)


def not_found(entity: str, message: str | None = None) -> ApiError:
    code = f"{entity.upper()}_NOT_FOUND"
    return ApiError(404, code, message or f"{entity.replace('_', ' ').capitalize()} not found.")


def conflict(code: str, message: str, details: Sequence[dict[str, Any]] | None = None) -> ApiError:
    return ApiError(409, code, message, details)


def unprocessable(
    code: str = "VALIDATION_FAILED",
    message: str = "One or more fields are invalid.",
    details: Sequence[dict[str, Any]] | None = None,
) -> ApiError:
    return ApiError(422, code, message, details)


def field_error(field: str, issue: str) -> dict[str, Any]:
    return {"field": field, "issue": issue}


# ---- handlers -------------------------------------------------------------------------------
def _loc_to_field(loc: Sequence[Any]) -> str:
    parts = [str(p) for p in loc if p not in ("body", "query", "path", "header")]
    return ".".join(parts) if parts else str(loc[-1]) if loc else ""


async def _api_error_handler(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ApiError)
    return JSONResponse(error_body(exc.code, exc.message, exc.details), exc.status_code, headers=exc.headers)


async def _validation_handler(_: Request, exc: Exception) -> JSONResponse:
    # RequestValidationError (FastAPI) or pydantic.ValidationError raised by model_validate inside a handler
    assert isinstance(exc, (RequestValidationError, ValidationError))
    details = [field_error(_loc_to_field(e.get("loc", ())), str(e.get("msg", "invalid"))) for e in exc.errors()]
    return JSONResponse(error_body("VALIDATION_FAILED", "One or more fields are invalid.", details), 422)


_HTTP_CODES = {
    400: "BAD_REQUEST",
    401: "UNAUTHENTICATED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    413: "FILE_TOO_LARGE",
    415: "UNSUPPORTED_MEDIA_TYPE",
    429: "RATE_LIMITED",
}


async def _http_handler(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    code = _HTTP_CODES.get(exc.status_code, "HTTP_ERROR")
    message = exc.detail if isinstance(exc.detail, str) else "Request failed."
    if exc.status_code == 404:
        message = "Resource not found."
    return JSONResponse(error_body(code, message), exc.status_code, headers=getattr(exc, "headers", None))


async def _unhandled_handler(_: Request, exc: Exception) -> JSONResponse:
    log.exception("unhandled error", exc_info=exc)
    return JSONResponse(error_body("INTERNAL_ERROR", "An unexpected error occurred."), 500)


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ApiError, _api_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_handler)
    app.add_exception_handler(ValidationError, _validation_handler)
    app.add_exception_handler(StarletteHTTPException, _http_handler)
    app.add_exception_handler(Exception, _unhandled_handler)
