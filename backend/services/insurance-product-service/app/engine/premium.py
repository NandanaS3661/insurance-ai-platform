"""Deterministic premium calculation and eligibility evaluation (SDD §3.5, §3.6).

The engine works on plain specs, not ORM rows, so it can be unit-tested and reused by the simulate
endpoint. All arithmetic uses ``Decimal`` with ROUND_HALF_UP at the points the SDD names.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any
from uuid import UUID

from app.engine.conditions import MISSING, evaluate
from app.engine.factors import RatingFactor
from insurance_shared.common import unprocessable

CENT = Decimal("0.01")
ZERO = Decimal("0")


def round_half_up(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def money(value: Decimal) -> float:
    """JSON representation of a monetary amount (2 decimal places, as in the SDD schemas)."""
    return float(round_half_up(value))


@dataclass(frozen=True)
class CoverageSpec:
    id: UUID
    code: str
    name: str
    is_mandatory: bool
    sum_insured_min: Decimal
    sum_insured_max: Decimal
    sum_insured_step: Decimal
    display_order: int = 0


@dataclass(frozen=True)
class PremiumRuleSpec:
    id: UUID
    rule_type: str
    amount: Decimal
    description: str
    coverage_id: UUID | None = None
    priority: int = 100
    factor_key: str | None = None
    operator: str | None = None
    comparison_value: Any = None
    adjustment_method: str | None = None


@dataclass(frozen=True)
class EligibilityRuleSpec:
    id: UUID
    factor_key: str
    operator: str
    comparison_value: Any
    failure_code: str
    failure_message: str
    priority: int = 100


@dataclass(frozen=True)
class VersionSpec:
    currency: str
    rating_factors: list[RatingFactor]
    coverages: list[CoverageSpec]
    premium_rules: list[PremiumRuleSpec] = field(default_factory=list)
    eligibility_rules: list[EligibilityRuleSpec] = field(default_factory=list)

    def factor_type(self, key: str | None) -> str | None:
        return next((f.type for f in self.rating_factors if f.key == key), None)


@dataclass(frozen=True)
class Selection:
    coverage: CoverageSpec
    sum_insured: Decimal


# ---- coverage selection -------------------------------------------------------------------------
def _detail(field_name: str, code: str, issue: str) -> dict[str, Any]:
    # ``code`` lets clients react to a specific problem (e.g. SUM_INSURED_INVALID) inside VALIDATION_FAILED.
    return {"field": field_name, "issue": issue, "code": code}


def validate_selection(version: VersionSpec, requested: list[dict[str, Any]]) -> list[Selection]:
    """Step 1 of §3.5: mandatory coverages present; each sum insured in range and on a step boundary."""
    by_code = {c.code: c for c in version.coverages}
    errors: list[dict[str, Any]] = []
    chosen: dict[str, Selection] = {}
    if not requested:
        errors.append(_detail("coverages", "COVERAGE_REQUIRED", "select at least one coverage"))
    for index, item in enumerate(requested):
        prefix = f"coverages[{index}]"
        raw_code = item.get("coverage_code")
        code = raw_code if isinstance(raw_code, str) else ""
        coverage = by_code.get(code)
        if coverage is None:
            errors.append(_detail(f"{prefix}.coverage_code", "UNKNOWN_COVERAGE", f"unknown coverage '{raw_code}'"))
            continue
        if code in chosen:
            errors.append(_detail(f"{prefix}.coverage_code", "DUPLICATE_COVERAGE", f"coverage '{code}' selected twice"))
            continue
        try:
            raw = item.get("sum_insured")
            if isinstance(raw, bool) or raw is None:
                raise InvalidOperation
            amount = Decimal(str(raw))
            if not amount.is_finite():
                raise InvalidOperation
        except InvalidOperation:
            errors.append(_detail(f"{prefix}.sum_insured", "SUM_INSURED_INVALID", "must be a number"))
            continue
        if not coverage.sum_insured_min <= amount <= coverage.sum_insured_max:
            errors.append(
                _detail(
                    f"{prefix}.sum_insured",
                    "SUM_INSURED_INVALID",
                    f"must be between {coverage.sum_insured_min} and {coverage.sum_insured_max}",
                )
            )
            continue
        if (amount - coverage.sum_insured_min) % coverage.sum_insured_step != 0:
            errors.append(
                _detail(
                    f"{prefix}.sum_insured",
                    "SUM_INSURED_INVALID",
                    f"must be {coverage.sum_insured_min} plus a multiple of {coverage.sum_insured_step}",
                )
            )
            continue
        chosen[code] = Selection(coverage, amount)
    for coverage in version.coverages:
        if coverage.is_mandatory and coverage.code not in chosen and coverage.code not in _codes(requested):
            errors.append(
                _detail("coverages", "MANDATORY_COVERAGE_MISSING", f"coverage '{coverage.code}' is mandatory")
            )
    if errors:
        raise unprocessable(details=errors)
    return sorted(chosen.values(), key=lambda s: (s.coverage.display_order, s.coverage.code))


def _codes(requested: list[dict[str, Any]]) -> set[str]:
    return {str(item.get("coverage_code")) for item in requested}


# ---- eligibility ------------------------------------------------------------------------------
def check_eligibility(version: VersionSpec, factors: dict[str, Any]) -> dict[str, Any]:
    """Evaluate every rule (no short-circuit) so the user sees all reasons (SDD §3.6)."""
    failures = []
    for rule in sorted(version.eligibility_rules, key=lambda r: (r.priority, str(r.id))):
        value = factors.get(rule.factor_key, MISSING)
        if not evaluate(rule.operator, value, rule.comparison_value, version.factor_type(rule.factor_key)):
            failures.append({"rule_id": str(rule.id), "code": rule.failure_code, "message": rule.failure_message})
    return {"eligible": not failures, "failures": failures}


# ---- premium ----------------------------------------------------------------------------------
def _apply(rule: PremiumRuleSpec, value: Decimal) -> Decimal:
    return value * rule.amount if rule.adjustment_method == "MULTIPLY" else value + rule.amount


def _matches(version: VersionSpec, rule: PremiumRuleSpec, factors: dict[str, Any]) -> bool:
    assert rule.operator is not None
    value = factors.get(rule.factor_key or "", MISSING)
    return evaluate(rule.operator, value, rule.comparison_value, version.factor_type(rule.factor_key))


def _by_priority(rules: list[PremiumRuleSpec]) -> list[PremiumRuleSpec]:
    return sorted(rules, key=lambda r: (r.priority, str(r.id)))


def calculate_premium(version: VersionSpec, factors: dict[str, Any], selections: list[Selection]) -> dict[str, Any]:
    """Steps 2-8 of SDD §3.5. Returns the ``PremiumBreakdown`` JSON structure."""
    rules = _by_priority(version.premium_rules)
    lines = []
    subtotal = ZERO
    for selection in selections:
        coverage = selection.coverage
        base_rule = next(
            (r for r in rules if r.coverage_id == coverage.id and r.rule_type in ("BASE_RATE", "FIXED_BASE")), None
        )
        if base_rule is None:
            # Publish-readiness (PR-19) prevents this for published versions; drafts can be simulated.
            raise unprocessable(
                "VERSION_NOT_READY",
                "The product version is not ready for pricing.",
                [_detail("coverages", "MISSING_BASE_RULE", f"coverage {coverage.code} has no base rule")],
            )
        base = selection.sum_insured * base_rule.amount if base_rule.rule_type == "BASE_RATE" else base_rule.amount
        value = base
        adjustments = []
        for rule in rules:
            if rule.rule_type == "ADJUSTMENT" and rule.coverage_id == coverage.id and _matches(version, rule, factors):
                after = _apply(rule, value)
                adjustments.append(_adjustment(rule, value, after))
                value = after
        amount = round_half_up(value)
        subtotal += amount
        lines.append(
            {
                "coverage_code": coverage.code,
                "sum_insured": money(selection.sum_insured),
                "base_rule_id": str(base_rule.id),
                "base": money(base),
                "adjustments": adjustments,
                "amount": money(amount),
            }
        )

    product_adjustments = []
    for rule in rules:
        if rule.rule_type == "ADJUSTMENT" and rule.coverage_id is None and _matches(version, rule, factors):
            after = _apply(rule, subtotal)
            product_adjustments.append(_adjustment(rule, subtotal, after))
            subtotal = after

    minimum_applied = False
    minimum = next((r for r in rules if r.rule_type == "MINIMUM_PREMIUM"), None)
    if minimum is not None and subtotal < minimum.amount:
        subtotal = minimum.amount
        minimum_applied = True

    subtotal = round_half_up(subtotal)
    if subtotal < 0:
        subtotal = ZERO

    taxes = []
    tax_total = ZERO
    for rule in rules:
        if rule.rule_type == "TAX_PERCENT":
            tax = round_half_up(subtotal * rule.amount)
            tax_total += tax
            taxes.append(
                {
                    "rule_id": str(rule.id),
                    "description": rule.description,
                    "rate": str(rule.amount),
                    "amount": money(tax),
                }
            )

    total = subtotal + tax_total
    return {
        "lines": lines,
        "product_adjustments": product_adjustments,
        "minimum_premium_applied": minimum_applied,
        "minimum_premium_rule_id": str(minimum.id) if minimum_applied and minimum else None,
        "subtotal": money(subtotal),
        "taxes": taxes,
        "total": money(total),
        "currency": version.currency,
    }


def _adjustment(rule: PremiumRuleSpec, before: Decimal, after: Decimal) -> dict[str, Any]:
    return {"rule_id": str(rule.id), "description": rule.description, "before": money(before), "after": money(after)}


def total_of(breakdown: dict[str, Any]) -> Decimal:
    return Decimal(str(breakdown["total"])).quantize(CENT)
