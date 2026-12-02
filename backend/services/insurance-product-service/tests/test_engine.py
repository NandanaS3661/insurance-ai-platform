"""Unit tests for the rating engine: T-PR-01 (premium fixtures), T-PR-02 (operators), T-PR-03 (derived age)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest

from app.engine.conditions import MISSING, comparison_problem, evaluate
from app.engine.factors import RatingFactor, completed_years, parse_rating_factors, resolve_factors
from app.engine.premium import (
    CoverageSpec,
    EligibilityRuleSpec,
    PremiumRuleSpec,
    VersionSpec,
    calculate_premium,
    check_eligibility,
    round_half_up,
    validate_selection,
)
from insurance_shared.common import ApiError

A = CoverageSpec(uuid4(), "HOSP", "Hospitalisation", True, Decimal(100000), Decimal(1000000), Decimal(50000), 1)
B = CoverageSpec(uuid4(), "OPD", "Out-patient", False, Decimal(10000), Decimal(100000), Decimal(10000), 2)
FACTORS = [
    RatingFactor(key="applicant_age", label="Age", type="INTEGER", required=True, min=Decimal(0), max=Decimal(120)),
    RatingFactor(key="tobacco_user", label="Tobacco", type="BOOLEAN", required=True),
    RatingFactor(key="city_tier", label="City", type="ENUM", allowed_values=["TIER_1", "TIER_2"]),
]


def base(cov: CoverageSpec, rate: str) -> PremiumRuleSpec:
    return PremiumRuleSpec(uuid4(), "BASE_RATE", Decimal(rate), "base", coverage_id=cov.id, priority=10)


def fixed(cov: CoverageSpec, amount: str) -> PremiumRuleSpec:
    return PremiumRuleSpec(uuid4(), "FIXED_BASE", Decimal(amount), "fixed", coverage_id=cov.id, priority=10)


def adj(
    key: str, op: str, cmp: Any, method: str, amount: str, cov: CoverageSpec | None = A, priority: int = 20
) -> PremiumRuleSpec:
    return PremiumRuleSpec(
        uuid4(),
        "ADJUSTMENT",
        Decimal(amount),
        f"{key} {op}",
        coverage_id=cov.id if cov else None,
        priority=priority,
        factor_key=key,
        operator=op,
        comparison_value=cmp,
        adjustment_method=method,
    )


def minimum(amount: str) -> PremiumRuleSpec:
    return PremiumRuleSpec(uuid4(), "MINIMUM_PREMIUM", Decimal(amount), "minimum", priority=90)


def tax(rate: str) -> PremiumRuleSpec:
    return PremiumRuleSpec(uuid4(), "TAX_PERCENT", Decimal(rate), "tax", priority=95)


def run(rules: list[PremiumRuleSpec], selections: list[tuple[str, int]], **factors: Any) -> dict[str, Any]:
    version = VersionSpec("INR", FACTORS, [A, B], rules)
    chosen = validate_selection(version, [{"coverage_code": c, "sum_insured": si} for c, si in selections])
    values = {"applicant_age": 36, "tobacco_user": False, **factors}
    return calculate_premium(version, values, chosen)


HOSP_500K = [("HOSP", 500000)]
BOTH = [("HOSP", 200000), ("OPD", 10000)]

# (id, rules, selections, factors, expected subtotal, expected total)
PREMIUM_FIXTURES: list[tuple[str, list[PremiumRuleSpec], list[tuple[str, int]], dict[str, Any], str, str]] = [
    ("base-rate", [base(A, "0.015")], HOSP_500K, {}, "7500.00", "7500.00"),
    (
        "multiply-applies",
        [base(A, "0.015"), adj("tobacco_user", "EQ", True, "MULTIPLY", "1.25")],
        HOSP_500K,
        {"tobacco_user": True},
        "9375.00",
        "9375.00",
    ),
    (
        "multiply-skipped",
        [base(A, "0.015"), adj("tobacco_user", "EQ", True, "MULTIPLY", "1.25")],
        HOSP_500K,
        {},
        "7500.00",
        "7500.00",
    ),
    (
        "add-applies",
        [base(A, "0.015"), adj("applicant_age", "GT", 50, "ADD", "250")],
        HOSP_500K,
        {"applicant_age": 55},
        "7750.00",
        "7750.00",
    ),
    (
        "gt-boundary",
        [base(A, "0.015"), adj("applicant_age", "GT", 50, "ADD", "250")],
        HOSP_500K,
        {"applicant_age": 50},
        "7500.00",
        "7500.00",
    ),
    ("minimum-applied", [base(A, "0.015"), minimum("2000")], [("HOSP", 100000)], {}, "2000.00", "2000.00"),
    ("minimum-not-needed", [base(A, "0.015"), minimum("2000")], HOSP_500K, {}, "7500.00", "7500.00"),
    ("tax", [base(A, "0.015"), tax("0.18")], HOSP_500K, {}, "7500.00", "8850.00"),
    ("half-up-line", [fixed(A, "10.005")], HOSP_500K, {}, "10.01", "10.01"),
    (
        "fixed-multiply",
        [fixed(A, "1000"), adj("tobacco_user", "EQ", True, "MULTIPLY", "1.1")],
        HOSP_500K,
        {"tobacco_user": True},
        "1100.00",
        "1100.00",
    ),
    ("two-coverages", [base(A, "0.01"), fixed(B, "300")], BOTH, {}, "2300.00", "2300.00"),
    (
        "product-discount",
        [base(A, "0.01"), fixed(B, "300"), adj("tobacco_user", "EQ", False, "MULTIPLY", "0.9", None)],
        BOTH,
        {},
        "2070.00",
        "2070.00",
    ),
    (
        "product-add-negative",
        [base(A, "0.01"), fixed(B, "300"), adj("tobacco_user", "EQ", False, "ADD", "-500", None)],
        BOTH,
        {},
        "1800.00",
        "1800.00",
    ),
    (
        "floored-at-zero",
        [base(A, "0.01"), adj("tobacco_user", "EQ", False, "ADD", "-5000", None), tax("0.18")],
        [("HOSP", 200000)],
        {},
        "0.00",
        "0.00",
    ),
    (
        "priority-multiply-first",
        [
            fixed(A, "1000"),
            adj("tobacco_user", "EQ", False, "MULTIPLY", "2", priority=10),
            adj("tobacco_user", "EQ", False, "ADD", "100", priority=20),
        ],
        HOSP_500K,
        {},
        "2100.00",
        "2100.00",
    ),
    (
        "priority-add-first",
        [
            fixed(A, "1000"),
            adj("tobacco_user", "EQ", False, "MULTIPLY", "2", priority=20),
            adj("tobacco_user", "EQ", False, "ADD", "100", priority=10),
        ],
        HOSP_500K,
        {},
        "2200.00",
        "2200.00",
    ),
    ("tax-on-rounded-subtotal", [fixed(A, "333.333"), tax("0.18")], HOSP_500K, {}, "333.33", "393.33"),
    ("two-taxes-rounded-each", [fixed(A, "1000.05"), tax("0.09"), tax("0.09")], HOSP_500K, {}, "1000.05", "1180.05"),
    (
        "in-operator",
        [base(A, "0.015"), adj("city_tier", "IN", ["TIER_1"], "MULTIPLY", "1.2")],
        HOSP_500K,
        {"city_tier": "TIER_1"},
        "9000.00",
        "9000.00",
    ),
    (
        "between-inclusive",
        [base(A, "0.015"), adj("applicant_age", "BETWEEN", [18, 30], "MULTIPLY", "0.9")],
        HOSP_500K,
        {"applicant_age": 30},
        "6750.00",
        "6750.00",
    ),
    (
        "missing-optional-factor",
        [base(A, "0.015"), adj("city_tier", "NOT_IN", ["TIER_1"], "MULTIPLY", "2")],
        HOSP_500K,
        {},
        "7500.00",
        "7500.00",
    ),
]


@pytest.mark.parametrize(
    ("rules", "selections", "factors", "subtotal", "total"),
    [f[1:] for f in PREMIUM_FIXTURES],
    ids=[f[0] for f in PREMIUM_FIXTURES],
)
def test_premium_fixtures(  # T-PR-01
    rules: list[PremiumRuleSpec], selections: list[tuple[str, int]], factors: dict[str, Any], subtotal: str, total: str
) -> None:
    result = run(rules, selections, **factors)
    assert Decimal(str(result["subtotal"])) == Decimal(subtotal)
    assert Decimal(str(result["total"])) == Decimal(total)


def test_breakdown_records_every_applied_rule() -> None:
    loading = adj("tobacco_user", "EQ", True, "MULTIPLY", "1.25")
    result = run([base(A, "0.015"), loading, minimum("2000"), tax("0.18")], HOSP_500K, tobacco_user=True)
    line = result["lines"][0]
    assert line["base"] == 7500.0 and line["amount"] == 9375.0
    assert line["adjustments"] == [
        {"rule_id": str(loading.id), "description": loading.description, "before": 7500.0, "after": 9375.0}
    ]
    assert result["minimum_premium_applied"] is False
    assert result["taxes"][0]["amount"] == 1687.5 and result["total"] == 11062.5 and result["currency"] == "INR"


def test_round_half_up_not_bankers() -> None:
    assert round_half_up(Decimal("2.345")) == Decimal("2.35")
    assert round_half_up(Decimal("2.335")) == Decimal("2.34")
    assert round_half_up(Decimal("-2.345")) == Decimal("-2.35")


# ---- coverage selection (feeds T-PR-04) ---------------------------------------------------------
def selection_error(selections: list[dict[str, Any]]) -> list[str]:
    version = VersionSpec("INR", FACTORS, [A, B], [])
    with pytest.raises(ApiError) as caught:
        validate_selection(version, selections)
    assert caught.value.status_code == 422 and caught.value.code == "VALIDATION_FAILED"
    return [d["code"] for d in caught.value.details]


def test_selection_rules() -> None:
    assert selection_error([{"coverage_code": "HOSP", "sum_insured": 125000}]) == ["SUM_INSURED_INVALID"]
    assert selection_error([{"coverage_code": "HOSP", "sum_insured": 1050000}]) == ["SUM_INSURED_INVALID"]
    assert selection_error([{"coverage_code": "OPD", "sum_insured": 10000}]) == ["MANDATORY_COVERAGE_MISSING"]
    assert selection_error(
        [{"coverage_code": "NOPE", "sum_insured": 1}, {"coverage_code": "HOSP", "sum_insured": 1e5}]
    ) == ["UNKNOWN_COVERAGE"]
    assert selection_error([]) == ["COVERAGE_REQUIRED", "MANDATORY_COVERAGE_MISSING"]


# ---- T-PR-02 operators ------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("op", "value", "cmp", "kind", "expected"),
    [
        ("EQ", 5, 5, "INTEGER", True),
        ("EQ", 5, 6, "INTEGER", False),
        ("EQ", True, True, "BOOLEAN", True),
        ("EQ", True, 1, None, False),  # booleans never equal numbers
        ("NEQ", "TIER_1", "TIER_2", "ENUM", True),
        ("NEQ", 5, 5, "INTEGER", False),
        ("GT", 6, 5, "INTEGER", True),
        ("GT", 5, 5, "INTEGER", False),
        ("GTE", 5, 5, "INTEGER", True),
        ("LT", Decimal("4.99"), 5, "DECIMAL", True),
        ("LT", 5, 5, "INTEGER", False),
        ("LTE", 5, 5, "INTEGER", True),
        ("BETWEEN", 18, [18, 65], "INTEGER", True),
        ("BETWEEN", 65, [18, 65], "INTEGER", True),
        ("BETWEEN", 66, [18, 65], "INTEGER", False),
        ("BETWEEN", 17, [18, 65], "INTEGER", False),
        ("BETWEEN", date(2026, 1, 1), ["2025-12-31", "2026-01-01"], "DATE", True),
        ("IN", "TIER_1", ["TIER_1", "TIER_2"], "ENUM", True),
        ("IN", "TIER_3", ["TIER_1", "TIER_2"], "ENUM", False),
        ("NOT_IN", "TIER_3", ["TIER_1"], "ENUM", True),
        ("NOT_IN", "TIER_1", ["TIER_1"], "ENUM", False),
        ("EQ", Decimal("1.50"), "1.5", "DECIMAL", True),
    ],
)
def test_operator_truth_table(op: str, value: Any, cmp: Any, kind: str | None, expected: bool) -> None:  # T-PR-02
    assert evaluate(op, value, cmp, kind) is expected


@pytest.mark.parametrize("op", ["EQ", "NEQ", "GT", "GTE", "LT", "LTE", "IN", "NOT_IN", "BETWEEN"])
def test_missing_factor_is_false(op: str) -> None:  # T-PR-02
    cmp: Any = [1, 2] if op in ("IN", "NOT_IN", "BETWEEN") else 1
    assert evaluate(op, MISSING, cmp, "INTEGER") is False


def test_exists_operator() -> None:
    assert evaluate("EXISTS", MISSING, False) is True
    assert evaluate("EXISTS", MISSING, True) is False
    assert evaluate("EXISTS", 3, True) is True


def test_comparison_shape_checks() -> None:
    age, tier = FACTORS[0], FACTORS[2]
    assert comparison_problem("BETWEEN", [18, 65], age) is None
    assert comparison_problem("BETWEEN", [65, 18], age) == "BETWEEN low must not exceed high"
    assert comparison_problem("BETWEEN", [18], age) == "BETWEEN takes a [low, high] array"
    assert comparison_problem("IN", [], tier) == "IN takes a non-empty array"
    assert comparison_problem("IN", ["TIER_9"], tier) == "'TIER_9' is not an allowed value of 'city_tier'"
    assert comparison_problem("GT", "TIER_1", tier) == "GT needs a numeric or date factor"
    assert comparison_problem("EQ", True, age) == "value for 'applicant_age' must be a number"


# ---- eligibility ------------------------------------------------------------------------------
def test_eligibility_reports_every_failure() -> None:
    rules = [
        EligibilityRuleSpec(UUID(int=1), "applicant_age", "BETWEEN", [18, 65], "AGE_OUT_OF_RANGE", "Age 18-65"),
        EligibilityRuleSpec(UUID(int=2), "tobacco_user", "EQ", False, "TOBACCO", "No tobacco"),
        EligibilityRuleSpec(UUID(int=3), "city_tier", "EXISTS", True, "CITY_NEEDED", "City needed"),
    ]
    version = VersionSpec("INR", FACTORS, [A], [], rules)
    result = check_eligibility(version, {"applicant_age": 70, "tobacco_user": True})
    assert result["eligible"] is False
    assert [f["code"] for f in result["failures"]] == ["AGE_OUT_OF_RANGE", "TOBACCO", "CITY_NEEDED"]
    assert check_eligibility(version, {"applicant_age": 40, "tobacco_user": False, "city_tier": "TIER_1"}) == {
        "eligible": True,
        "failures": [],
    }


# ---- factors and T-PR-03 ----------------------------------------------------------------------
@pytest.mark.parametrize(
    ("born", "on", "years"),
    [
        (date(1990, 4, 12), date(2026, 4, 12), 36),  # birthday
        (date(1990, 4, 12), date(2026, 4, 11), 35),  # day before
        (date(2000, 2, 29), date(2026, 2, 28), 25),  # leap-day birth, common year
        (date(2000, 2, 29), date(2026, 3, 1), 26),
        (date(2000, 2, 29), date(2028, 2, 29), 28),
    ],
)
def test_completed_years(born: date, on: date, years: int) -> None:  # T-PR-03
    assert completed_years(born, on) == years


DERIVED = [
    RatingFactor(
        key="applicant_age",
        label="Age",
        type="INTEGER",
        required=True,
        min=Decimal(0),
        max=Decimal(120),
        derived_from="applicant.date_of_birth",
    ),
    RatingFactor(key="tobacco_user", label="Tobacco", type="BOOLEAN", required=True),
]


def test_derived_age_from_date_of_birth() -> None:  # T-PR-03
    today = date(2026, 4, 12)
    values = resolve_factors(DERIVED, {"tobacco_user": False}, {"date_of_birth": "1990-04-12"}, today)
    assert values == {"applicant_age": 36, "tobacco_user": False}
    day_before = resolve_factors(DERIVED, {"tobacco_user": False}, {"date_of_birth": "1990-04-13"}, today)
    assert day_before["applicant_age"] == 35


def factor_errors(supplied: dict[str, Any], applicant: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    with pytest.raises(ApiError) as caught:
        resolve_factors(DERIVED, supplied, applicant, date(2026, 1, 1))
    assert caught.value.status_code == 422
    return caught.value.details


def test_factor_validation_errors() -> None:
    assert factor_errors({"tobacco_user": False}) == [{"field": "factors.applicant_age", "issue": "is required"}]
    assert factor_errors({"applicant_age": 36, "tobacco_user": "no"}) == [
        {"field": "factors.tobacco_user", "issue": "must be true or false"}
    ]
    assert factor_errors({"applicant_age": True, "tobacco_user": False})[0]["issue"] == "must be a whole number"
    assert factor_errors({"applicant_age": 121, "tobacco_user": False})[0]["issue"] == "must be at most 120"
    assert factor_errors({"applicant_age": 30, "tobacco_user": False, "x": 1})[0] == {
        "field": "factors.x",
        "issue": "unknown rating factor",
    }
    both = factor_errors({"applicant_age": 30, "tobacco_user": False}, {"date_of_birth": "1990-01-01"})
    assert both[0]["field"] == "factors.applicant_age"


def test_rating_factor_definitions_are_validated() -> None:
    good = parse_rating_factors(
        [{"key": "city_tier", "label": "City", "type": "ENUM", "required": True, "allowed_values": ["A", "B"]}]
    )
    assert good[0].as_json() == {
        "key": "city_tier",
        "label": "City",
        "type": "ENUM",
        "required": True,
        "allowed_values": ["A", "B"],
    }
    bad = [
        {"key": "Bad Key", "label": "x", "type": "TEXT"},
        {"key": "flag", "label": "x", "type": "BOOLEAN", "min": 1},
        {"key": "tier", "label": "x", "type": "ENUM"},
        {"key": "dob_age", "label": "x", "type": "TEXT", "derived_from": "applicant.date_of_birth"},
        {"key": "flag", "label": "x", "type": "BOOLEAN"},
        {"key": "flag", "label": "y", "type": "BOOLEAN"},
    ]
    with pytest.raises(ApiError) as caught:
        parse_rating_factors(bad)
    fields = [d["field"] for d in caught.value.details]
    assert fields == [
        "rating_factors[0]",
        "rating_factors[1]",
        "rating_factors[2]",
        "rating_factors[3]",
        "rating_factors",
    ]
