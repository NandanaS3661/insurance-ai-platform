"""JSON logging, request context and redaction (SDD §1.5.6, §12.6)."""

from insurance_shared.logging.context import current_request_id, current_user, set_request_id, set_user
from insurance_shared.logging.redaction import redact_text
from insurance_shared.logging.setup import configure_logging, get_logger

__all__ = [
    "configure_logging",
    "current_request_id",
    "current_user",
    "get_logger",
    "redact_text",
    "set_request_id",
    "set_user",
]
