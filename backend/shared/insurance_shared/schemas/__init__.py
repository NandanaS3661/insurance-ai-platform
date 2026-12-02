"""Shared Pydantic models and enumerations used across services (SDD §1.5, §11.6)."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Generic, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class Role(StrEnum):
    CLIENT = "CLIENT"
    AGENT = "AGENT"
    ADMIN = "ADMIN"
    SERVICE = "SERVICE"


class ActorRole(StrEnum):
    CLIENT = "CLIENT"
    AGENT = "AGENT"
    ADMIN = "ADMIN"
    SERVICE = "SERVICE"
    SYSTEM = "SYSTEM"
    ANONYMOUS = "ANONYMOUS"


class ApplicationDocumentType(StrEnum):
    IDENTITY_PROOF = "IDENTITY_PROOF"
    ADDRESS_PROOF = "ADDRESS_PROOF"
    AGE_PROOF = "AGE_PROOF"
    INCOME_PROOF = "INCOME_PROOF"
    MEDICAL_REPORT = "MEDICAL_REPORT"
    VEHICLE_REGISTRATION = "VEHICLE_REGISTRATION"
    PROPERTY_PROOF = "PROPERTY_PROOF"
    PHOTOGRAPH = "PHOTOGRAPH"
    OTHER = "OTHER"


class ClaimDocumentType(StrEnum):
    CLAIM_FORM = "CLAIM_FORM"
    INCIDENT_PROOF = "INCIDENT_PROOF"
    BILL_OR_INVOICE = "BILL_OR_INVOICE"
    MEDICAL_REPORT = "MEDICAL_REPORT"
    PHOTOGRAPH = "PHOTOGRAPH"
    IDENTITY_PROOF = "IDENTITY_PROOF"
    OTHER = "OTHER"


class InsuranceLine(StrEnum):
    HEALTH = "HEALTH"
    LIFE = "LIFE"
    MOTOR = "MOTOR"
    HOME = "HOME"


ALLOWED_DOCUMENT_CONTENT_TYPES = ("application/pdf", "image/jpeg", "image/png")
MAX_DOCUMENT_BYTES = 10 * 1024 * 1024  # D-13


class ErrorDetail(BaseModel):
    field: str | None = None
    issue: str


class ErrorBody(BaseModel):
    code: str
    message: str
    details: list[ErrorDetail] = Field(default_factory=list)
    request_id: str | None = None


class ErrorResponse(BaseModel):
    """Standard error response (SDD §1.5.3)."""

    error: ErrorBody


class Page(BaseModel, Generic[T]):
    """Standard paginated response (SDD §1.5.2)."""

    items: list[T]
    page: int
    page_size: int
    total: int


class EventActor(BaseModel):
    id: UUID | None = None
    role: str


class EventEnvelope(BaseModel):
    """Outbox event envelope (SDD §11.6)."""

    model_config = ConfigDict(extra="forbid")

    event_id: UUID
    event_type: str
    event_version: int = 1
    occurred_at: datetime
    producer: str
    aggregate_type: str
    aggregate_id: UUID
    request_id: str | None = None
    actor: EventActor
    payload: dict[str, Any]
