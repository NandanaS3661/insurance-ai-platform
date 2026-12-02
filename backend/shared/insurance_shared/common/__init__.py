"""Common building blocks: config, errors, DB, pagination, idempotency, outbox, audit, HTTP, state machines.

Exports are resolved lazily (PEP 562) so that importing one submodule (e.g. ``common.errors`` from the security
package) never imports the whole package and creates import cycles.
"""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any

_EXPORTS: dict[str, str] = {
    "create_service_app": "app_factory",
    "route_auth_report": "app_factory",
    "record_audit": "audit",
    "audit_router": "audit_api",
    "ServiceSettings": "config",
    "Database": "db",
    "get_session": "db",
    "ApiError": "errors",
    "bad_request": "errors",
    "conflict": "errors",
    "field_error": "errors",
    "forbidden": "errors",
    "not_found": "errors",
    "unauthenticated": "errors",
    "unprocessable": "errors",
    "ServiceClient": "http_client",
    "begin_idempotent": "idempotency",
    "complete_idempotent": "idempotency",
    "idempotency_key_header": "idempotency",
    "request_hash": "idempotency",
    "OutboxDispatcher": "outbox",
    "Subscriber": "outbox",
    "add_event": "outbox",
    "outbox_counts": "outbox",
    "PageParams": "pagination",
    "page_params": "pagination",
    "page_response": "pagination",
    "paginate": "pagination",
    "parse_sort": "pagination",
    "StateMachine": "state_machine",
    "Transition": "state_machine",
}

__all__ = sorted(_EXPORTS)


def __getattr__(name: str) -> Any:
    module = _EXPORTS.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(f"{__name__}.{module}"), name)
    globals()[name] = value
    return value


if TYPE_CHECKING:  # static type checkers see the real symbols (explicit re-exports)
    from insurance_shared.common.app_factory import (
        create_service_app as create_service_app,
        route_auth_report as route_auth_report,
    )
    from insurance_shared.common.audit import record_audit as record_audit
    from insurance_shared.common.audit_api import audit_router as audit_router
    from insurance_shared.common.config import ServiceSettings as ServiceSettings
    from insurance_shared.common.db import Database as Database, get_session as get_session
    from insurance_shared.common.errors import (
        ApiError as ApiError,
        bad_request as bad_request,
        conflict as conflict,
        field_error as field_error,
        forbidden as forbidden,
        not_found as not_found,
        unauthenticated as unauthenticated,
        unprocessable as unprocessable,
    )
    from insurance_shared.common.http_client import ServiceClient as ServiceClient
    from insurance_shared.common.idempotency import (
        begin_idempotent as begin_idempotent,
        complete_idempotent as complete_idempotent,
        idempotency_key_header as idempotency_key_header,
        request_hash as request_hash,
    )
    from insurance_shared.common.outbox import (
        OutboxDispatcher as OutboxDispatcher,
        Subscriber as Subscriber,
        add_event as add_event,
        outbox_counts as outbox_counts,
    )
    from insurance_shared.common.pagination import (
        PageParams as PageParams,
        page_params as page_params,
        page_response as page_response,
        paginate as paginate,
        parse_sort as parse_sort,
    )
    from insurance_shared.common.state_machine import StateMachine as StateMachine, Transition as Transition
