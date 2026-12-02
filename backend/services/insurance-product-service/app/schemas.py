"""Request models and response serialisers for the Insurance Product Service (SDD §3.10)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models import Coverage, EligibilityRule, PremiumRule, Product, ProductRequiredDocument, ProductVersion, Quote

Line = Literal["HEALTH", "LIFE", "MOTOR", "HOME"]
DocumentType = Literal[
    "IDENTITY_PROOF",
    "ADDRESS_PROOF",
    "AGE_PROOF",
    "INCOME_PROOF",
    "MEDICAL_REPORT",
    "VEHICLE_REGISTRATION",
    "PROPERTY_PROOF",
    "PHOTOGRAPH",
    "OTHER",
]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---- pricing requests ---------------------------------------------------------------------------
class Applicant(Strict):
    date_of_birth: date | None = None


class CoverageChoice(Strict):
    coverage_code: str = Field(min_length=1, max_length=40)
    sum_insured: Decimal


class EligibilityRequest(Strict):
    factors: dict[str, Any] = Field(default_factory=dict)
    applicant: Applicant | None = None


class EstimateRequest(EligibilityRequest):
    coverages: list[CoverageChoice] = Field(max_length=50)


class SimulateRequest(EstimateRequest):
    compare_with_version_id: UUID | None = None


class QuoteRequest(EstimateRequest):
    product_id: UUID


class InternalQuoteRequest(EstimateRequest):
    product_id: UUID
    purpose: Literal["APPLICATION", "RENEWAL"]
    client_id: UUID
    requested_by: UUID
    requested_by_role: Literal["CLIENT", "AGENT", "ADMIN", "SERVICE"]


class AcceptQuoteRequest(Strict):
    reference_type: Literal["APPLICATION", "RENEWAL_REQUEST"]
    reference_id: UUID


# ---- admin requests -----------------------------------------------------------------------------
class CreateProductRequest(Strict):
    code: str = Field(pattern=r"^[A-Z0-9][A-Z0-9-]{2,29}$")
    name: str = Field(min_length=3, max_length=120)
    line: Line
    short_description: str = Field(min_length=10, max_length=500)
    currency: str = Field(default="INR", pattern=r"^[A-Z]{3}$")


class ProductPatch(Strict):
    version: int
    name: str | None = Field(None, min_length=3, max_length=120)
    short_description: str | None = Field(None, min_length=10, max_length=500)


class ProductStatusRequest(Strict):
    status: Literal["ACTIVE", "INACTIVE"]
    reason: str | None = Field(None, max_length=300)
    version: int


class NewDraftRequest(Strict):
    copy_from_version_id: UUID | None = None


class VersionPatch(Strict):
    version: int
    currency: str | None = Field(None, pattern=r"^[A-Z]{3}$")
    term_months: int | None = Field(None, ge=1, le=600)
    renewal_window_days: int | None = Field(None, ge=0, le=365)
    quote_validity_days: int | None = Field(None, ge=1, le=365)
    description: str | None = Field(None, max_length=2000)
    terms_text: str | None = Field(None, max_length=20000)
    rating_factors: list[dict[str, Any]] | None = None
    effective_from: date | None = None


class CoverageItem(Strict):
    code: str = Field(pattern=r"^[A-Z0-9_]{2,40}$")
    name: str = Field(min_length=3, max_length=120)
    description: str = Field(min_length=1, max_length=2000)
    is_mandatory: bool = False
    sum_insured_min: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    sum_insured_max: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    sum_insured_step: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    deductible_amount: Decimal | None = Field(None, ge=0, max_digits=14, decimal_places=2)
    waiting_period_days: int | None = Field(None, ge=0)
    exclusions_text: str | None = Field(None, max_length=5000)
    display_order: int = 0


class PremiumRuleItem(Strict):
    coverage_code: str | None = None
    rule_type: Literal["BASE_RATE", "FIXED_BASE", "ADJUSTMENT", "MINIMUM_PREMIUM", "TAX_PERCENT"]
    priority: int = 100
    factor_key: str | None = None
    operator: Literal["EQ", "NEQ", "GT", "GTE", "LT", "LTE", "BETWEEN", "IN", "NOT_IN"] | None = None
    comparison_value: Any = None
    adjustment_method: Literal["MULTIPLY", "ADD"] | None = None
    amount: Decimal = Field(max_digits=18, decimal_places=8)
    description: str = Field(min_length=3, max_length=300)


class EligibilityRuleItem(Strict):
    factor_key: str
    operator: Literal["EQ", "NEQ", "GT", "GTE", "LT", "LTE", "BETWEEN", "IN", "NOT_IN", "EXISTS"]
    comparison_value: Any
    failure_code: str = Field(pattern=r"^[A-Z0-9_]{3,60}$")
    failure_message: str = Field(min_length=5, max_length=300)
    priority: int = 100


class RequiredDocumentItem(Strict):
    document_type: DocumentType
    is_mandatory: bool = True
    description: str = Field(min_length=3, max_length=300)
    max_files: int = Field(1, ge=1, le=10)


class ReplaceCoverages(Strict):
    version: int
    items: list[CoverageItem] = Field(max_length=50)


class ReplacePremiumRules(Strict):
    version: int
    items: list[PremiumRuleItem] = Field(max_length=200)


class ReplaceEligibilityRules(Strict):
    version: int
    items: list[EligibilityRuleItem] = Field(max_length=100)


class ReplaceRequiredDocuments(Strict):
    version: int
    items: list[RequiredDocumentItem] = Field(max_length=20)


class PublishRequest(Strict):
    version: int
    effective_from: date | None = None
    allow_no_documents: bool = False


# ---- serialisers --------------------------------------------------------------------------------
def _num(value: Decimal | None) -> float | None:
    return None if value is None else float(value)


def product_summary(product: Product, current: ProductVersion | None) -> dict[str, Any]:
    return {
        "id": str(product.id),
        "code": product.code,
        "name": product.name,
        "line": product.line,
        "short_description": product.short_description,
        "status": product.status,
        "current_version": (
            {
                "id": str(current.id),
                "version_no": current.version_no,
                "currency": current.currency,
                "term_months": current.term_months,
            }
            if current
            else None
        ),
        "starting_from": None,  # reserved [PENDING D-26]
    }


def product_admin_fields(product: Product) -> dict[str, Any]:
    return {
        "status_reason": product.status_reason,
        "is_synthetic": product.is_synthetic,
        "created_by": str(product.created_by),
        "version": product.version,
        "created_at": product.created_at.isoformat(),
        "updated_at": product.updated_at.isoformat(),
        "deleted_at": product.deleted_at.isoformat() if product.deleted_at else None,
    }


def coverage_json(c: Coverage) -> dict[str, Any]:
    return {
        "id": str(c.id),
        "code": c.code,
        "name": c.name,
        "description": c.description,
        "is_mandatory": c.is_mandatory,
        "sum_insured_min": _num(c.sum_insured_min),
        "sum_insured_max": _num(c.sum_insured_max),
        "sum_insured_step": _num(c.sum_insured_step),
        "deductible_amount": _num(c.deductible_amount),
        "waiting_period_days": c.waiting_period_days,
        "exclusions_text": c.exclusions_text,
        "display_order": c.display_order,
    }


def document_json(d: ProductRequiredDocument) -> dict[str, Any]:
    return {
        "document_type": d.document_type,
        "is_mandatory": d.is_mandatory,
        "description": d.description,
        "max_files": d.max_files,
    }


def version_public(v: ProductVersion) -> dict[str, Any]:
    """``ProductDetail.version``: everything a customer may see, never the rules."""
    return {
        "id": str(v.id),
        "version_no": v.version_no,
        "status": v.status,
        "currency": v.currency,
        "term_months": v.term_months,
        "renewal_window_days": v.renewal_window_days,
        "quote_validity_days": v.quote_validity_days,
        "description": v.description,
        "terms_text": v.terms_text,
        "effective_from": v.effective_from.isoformat() if v.effective_from else None,
        "rating_factors": v.rating_factors,
        "coverages": [coverage_json(c) for c in v.coverages],
        "required_documents": [document_json(d) for d in v.required_documents],
    }


def premium_rule_json(r: PremiumRule, codes: dict[UUID, str]) -> dict[str, Any]:
    return {
        "id": str(r.id),
        "coverage_code": codes.get(r.coverage_id) if r.coverage_id else None,
        "rule_type": r.rule_type,
        "priority": r.priority,
        "factor_key": r.factor_key,
        "operator": r.operator,
        "comparison_value": r.comparison_value,
        "adjustment_method": r.adjustment_method,
        "amount": f"{r.amount:.8f}",
        "description": r.description,
    }


def eligibility_rule_json(r: EligibilityRule) -> dict[str, Any]:
    return {
        "id": str(r.id),
        "factor_key": r.factor_key,
        "operator": r.operator,
        "comparison_value": r.comparison_value,
        "failure_code": r.failure_code,
        "failure_message": r.failure_message,
        "priority": r.priority,
    }


def version_admin(v: ProductVersion) -> dict[str, Any]:
    codes = {c.id: c.code for c in v.coverages}
    return {
        **version_public(v),
        "product_id": str(v.product_id),
        "premium_rules": [premium_rule_json(r, codes) for r in v.premium_rules],
        "eligibility_rules": [eligibility_rule_json(r) for r in v.eligibility_rules],
        "published_at": v.published_at.isoformat() if v.published_at else None,
        "published_by": str(v.published_by) if v.published_by else None,
        "retired_at": v.retired_at.isoformat() if v.retired_at else None,
        "based_on_version_id": str(v.based_on_version_id) if v.based_on_version_id else None,
        "created_at": v.created_at.isoformat(),
        "updated_at": v.updated_at.isoformat(),
        "version": v.version,
    }


def version_list_item(v: ProductVersion) -> dict[str, Any]:
    return {
        "id": str(v.id),
        "version_no": v.version_no,
        "status": v.status,
        "currency": v.currency,
        "term_months": v.term_months,
        "effective_from": v.effective_from.isoformat() if v.effective_from else None,
        "published_at": v.published_at.isoformat() if v.published_at else None,
        "retired_at": v.retired_at.isoformat() if v.retired_at else None,
        "based_on_version_id": str(v.based_on_version_id) if v.based_on_version_id else None,
        "created_at": v.created_at.isoformat(),
        "version": v.version,
    }


def effective_status(q: Quote, now: datetime | None = None) -> str:
    if q.status == "ACCEPTED":
        return "ACCEPTED"
    return "EXPIRED" if q.valid_until <= (now or datetime.now(UTC)) else "ISSUED"


def quote_json(q: Quote, version_no: int) -> dict[str, Any]:
    return {
        "id": str(q.id),
        "quote_number": q.quote_number,
        "product_id": str(q.product_id),
        "product_version_id": str(q.product_version_id),
        "version_no": version_no,
        "purpose": q.purpose,
        "client_id": str(q.client_id) if q.client_id else None,
        "requested_by": str(q.requested_by),
        "requested_by_role": q.requested_by_role,
        "input_factors": q.input_factors,
        "selected_coverages": q.selected_coverages,
        "premium_breakdown": q.premium_breakdown,
        "total_premium": float(q.total_premium),
        "currency": q.currency,
        "status": q.status,
        "effective_status": effective_status(q),
        "valid_until": q.valid_until.isoformat(),
        "accepted_reference_type": q.accepted_reference_type,
        "accepted_reference_id": str(q.accepted_reference_id) if q.accepted_reference_id else None,
        "accepted_at": q.accepted_at.isoformat() if q.accepted_at else None,
        "created_at": q.created_at.isoformat(),
    }
