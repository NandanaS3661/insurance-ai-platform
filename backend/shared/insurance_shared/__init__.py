"""Shared building blocks for all Insurance Platform services.

Subpackages:
- ``common``   configuration, errors, database, pagination, idempotency, outbox, audit, HTTP client,
               state machines, health endpoints and the service app factory.
- ``security`` JWT verification, role/scope dependencies, service tokens.
- ``logging``  JSON logging, request-id context, redaction.
- ``schemas``  shared Pydantic models and enumerations.
"""

__version__ = "1.0.0"
