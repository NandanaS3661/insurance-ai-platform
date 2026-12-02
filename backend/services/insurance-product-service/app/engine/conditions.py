"""Rule conditions: operators on one factor (SDD §3.5-3.6).

``EQ, NEQ, GT, GTE, LT, LTE`` compare with a scalar, ``BETWEEN`` takes ``[low, high]`` (inclusive),
``IN``/``NOT_IN`` take a non-empty array, and ``EXISTS`` (eligibility only) takes ``true``/``false``.
A condition on a factor that was not supplied is false (except ``EXISTS false``).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from app.engine.factors import NUMERIC_TYPES, RatingFactor

SCALAR_OPERATORS = {"EQ", "NEQ", "GT", "GTE", "LT", "LTE"}
ORDERING_OPERATORS = {"GT", "GTE", "LT", "LTE", "BETWEEN"}
PREMIUM_OPERATORS = SCALAR_OPERATORS | {"BETWEEN", "IN", "NOT_IN"}
ELIGIBILITY_OPERATORS = PREMIUM_OPERATORS | {"EXISTS"}

MISSING = object()


def _normalise(value: Any, factor_type: str | None) -> Any:
    """Bring a comparison value to the same Python type as the factor value."""
    if isinstance(value, bool) or value is None:
        return value
    if factor_type in NUMERIC_TYPES or (factor_type is None and isinstance(value, (int, float, Decimal))):
        return Decimal(str(value))
    if factor_type == "DATE":
        return value if isinstance(value, date) else date.fromisoformat(str(value))
    return value


def evaluate(operator: str, factor_value: Any, comparison: Any, factor_type: str | None = None) -> bool:
    """Evaluate one condition. ``factor_value`` is ``MISSING`` when the factor was not supplied."""
    if operator == "EXISTS":
        return (factor_value is not MISSING) == bool(comparison)
    if factor_value is MISSING:
        return False
    value = _normalise(factor_value, factor_type)
    if operator in ("IN", "NOT_IN"):
        members = [_normalise(v, factor_type) for v in comparison]
        found = any(_equal(value, m) for m in members)
        return found if operator == "IN" else not found
    if operator == "BETWEEN":
        low, high = (_normalise(v, factor_type) for v in comparison)
        return bool(low <= value <= high)
    other = _normalise(comparison, factor_type)
    if operator == "EQ":
        return _equal(value, other)
    if operator == "NEQ":
        return not _equal(value, other)
    if operator == "GT":
        return bool(value > other)
    if operator == "GTE":
        return bool(value >= other)
    if operator == "LT":
        return bool(value < other)
    if operator == "LTE":
        return bool(value <= other)
    raise ValueError(f"unsupported operator {operator}")


def _equal(a: Any, b: Any) -> bool:
    # bool is a subclass of int in Python: never let True equal 1.
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a is b
    return bool(a == b)


def comparison_problem(operator: str, comparison: Any, factor: RatingFactor) -> str | None:
    """Check that ``comparison`` suits the operator and the factor type (PR-16/PR-17 validation)."""
    if operator == "EXISTS":
        return None if isinstance(comparison, bool) else "EXISTS takes true or false"
    if operator in ORDERING_OPERATORS and factor.type not in NUMERIC_TYPES | {"DATE"}:
        return f"{operator} needs a numeric or date factor"
    if operator == "BETWEEN":
        if not isinstance(comparison, list) or len(comparison) != 2:
            return "BETWEEN takes a [low, high] array"
        problems = [_value_problem(v, factor) for v in comparison]
        if any(problems):
            return next(p for p in problems if p)
        low, high = (_normalise(v, factor.type) for v in comparison)
        return None if low <= high else "BETWEEN low must not exceed high"
    if operator in ("IN", "NOT_IN"):
        if not isinstance(comparison, list) or not comparison:
            return f"{operator} takes a non-empty array"
        return next((p for p in (_value_problem(v, factor) for v in comparison) if p), None)
    if isinstance(comparison, list):
        return f"{operator} takes a single value"
    return _value_problem(comparison, factor)


def _value_problem(value: Any, factor: RatingFactor) -> str | None:
    kind = factor.type
    if kind == "BOOLEAN":
        return None if isinstance(value, bool) else f"value for '{factor.key}' must be true or false"
    if kind in NUMERIC_TYPES:
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            return f"value for '{factor.key}' must be a number"
        try:
            Decimal(str(value))
        except InvalidOperation:
            return f"value for '{factor.key}' must be a number"
        return None
    if kind == "DATE":
        try:
            date.fromisoformat(str(value))
        except ValueError:
            return f"value for '{factor.key}' must be a date (YYYY-MM-DD)"
        return None
    if kind == "ENUM":
        return (
            None if value in (factor.allowed_values or []) else f"'{value}' is not an allowed value of '{factor.key}'"
        )
    return None if isinstance(value, str) else f"value for '{factor.key}' must be text"
