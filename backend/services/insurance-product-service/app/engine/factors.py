"""Rating factor definitions and input validation (SDD §3.4).

A version declares the factors its rules may use. Inputs are validated against those declarations and
normalised to Python types (``int``, ``Decimal``, ``bool``, ``date``, ``str``) before any rule runs.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from insurance_shared.common import field_error, unprocessable

FactorType = Literal["INTEGER", "DECIMAL", "BOOLEAN", "DATE", "ENUM", "TEXT"]
NUMERIC_TYPES = {"INTEGER", "DECIMAL"}
SUPPORTED_DERIVATIONS = {"applicant.date_of_birth"}
MAX_TEXT_LENGTH = 500


class RatingFactor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(pattern=r"^[a-z][a-z0-9_]{1,40}$")
    label: str = Field(min_length=1, max_length=120)
    type: FactorType
    required: bool = False
    min: Decimal | None = None
    max: Decimal | None = None
    allowed_values: list[str] | None = None
    derived_from: str | None = None

    @model_validator(mode="after")
    def _shape(self) -> RatingFactor:
        if (self.min is not None or self.max is not None) and self.type not in NUMERIC_TYPES:
            raise ValueError("min/max are allowed for INTEGER and DECIMAL factors only")
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError("min must not be greater than max")
        if self.type == "ENUM":
            values = self.allowed_values or []
            if not 1 <= len(values) <= 50:
                raise ValueError("ENUM factors need 1-50 allowed_values")
            if len(set(values)) != len(values):
                raise ValueError("allowed_values must be unique")
        elif self.allowed_values is not None:
            raise ValueError("allowed_values is allowed for ENUM factors only")
        if self.derived_from is not None:
            if self.derived_from not in SUPPORTED_DERIVATIONS:
                raise ValueError(f"derived_from must be one of {sorted(SUPPORTED_DERIVATIONS)}")
            if self.type != "INTEGER":
                raise ValueError("a factor derived from a date of birth must be INTEGER (age in years)")
        return self

    def as_json(self) -> dict[str, Any]:
        data = self.model_dump(mode="json", exclude_none=True)
        for bound in ("min", "max"):
            if bound in data:
                value = getattr(self, bound)
                data[bound] = int(value) if value == value.to_integral_value() else float(value)
        return data


def parse_rating_factors(raw: Any) -> list[RatingFactor]:
    """Validate a ``rating_factors`` array (raises 422 with per-item details)."""
    if not isinstance(raw, list):
        raise unprocessable(details=[field_error("rating_factors", "must be an array")])
    factors: list[RatingFactor] = []
    errors: list[dict[str, Any]] = []
    for index, item in enumerate(raw):
        try:
            factors.append(RatingFactor.model_validate(item))
        except ValueError as exc:  # pydantic.ValidationError is a ValueError
            errors.append(field_error(f"rating_factors[{index}]", _first_message(exc)))
    keys = [f.key for f in factors]
    for key in sorted({k for k in keys if keys.count(k) > 1}):
        errors.append(field_error("rating_factors", f"duplicate key '{key}'"))
    if errors:
        raise unprocessable(details=errors)
    return factors


def _first_message(exc: ValueError) -> str:
    errors = getattr(exc, "errors", None)
    if callable(errors):
        first = errors()[0]
        loc = ".".join(str(p) for p in first.get("loc", ()))
        msg = str(first.get("msg", "invalid")).removeprefix("Value error, ")
        return f"{loc}: {msg}" if loc else msg
    return str(exc)


def completed_years(born: date, on: date) -> int:
    """Age in completed years; a person born on 29 Feb has their birthday on 1 Mar in common years."""
    years = on.year - born.year
    if (on.month, on.day) < (born.month, born.day):
        years -= 1
    return years


def resolve_factors(
    definitions: list[RatingFactor],
    supplied: dict[str, Any] | None,
    applicant: dict[str, Any] | None,
    today: date,
) -> dict[str, Any]:
    """Validate supplied values, derive declared values, and return normalised factors.

    Raises 422 ``VALIDATION_FAILED`` for unknown keys, wrong types, out-of-range values and missing
    required factors (a missing factor is never an eligibility failure — SDD §3.6).
    """
    supplied = dict(supplied or {})
    errors: list[dict[str, Any]] = []
    by_key = {d.key: d for d in definitions}
    for key in sorted(set(supplied) - set(by_key)):
        errors.append(field_error(f"factors.{key}", "unknown rating factor"))

    dob = _applicant_dob(applicant, errors)
    resolved: dict[str, Any] = {}
    for definition in definitions:
        field = f"factors.{definition.key}"
        if definition.derived_from and dob is not None:
            if definition.key in supplied:
                errors.append(field_error(field, "is derived from applicant.date_of_birth; do not send both"))
                continue
            value: Any = completed_years(dob, today)
        elif definition.key in supplied and supplied[definition.key] is not None:
            try:
                value = _coerce(definition, supplied[definition.key])
            except ValueError as exc:
                errors.append(field_error(field, str(exc)))
                continue
        else:
            if definition.required:
                errors.append(field_error(field, "is required"))
            continue
        problem = _check_bounds(definition, value)
        if problem:
            errors.append(field_error(field, problem))
            continue
        resolved[definition.key] = value
    if errors:
        raise unprocessable(details=errors)
    return resolved


def _applicant_dob(applicant: dict[str, Any] | None, errors: list[dict[str, Any]]) -> date | None:
    if not applicant or applicant.get("date_of_birth") in (None, ""):
        return None
    raw = applicant["date_of_birth"]
    try:
        return raw if isinstance(raw, date) else date.fromisoformat(str(raw))
    except ValueError:
        errors.append(field_error("applicant.date_of_birth", "must be a date (YYYY-MM-DD)"))
        return None


def _coerce(definition: RatingFactor, raw: Any) -> Any:
    kind = definition.type
    if kind == "INTEGER":
        if isinstance(raw, bool) or not isinstance(raw, int):
            raise ValueError("must be a whole number")
        return raw
    if kind == "DECIMAL":
        if isinstance(raw, bool) or not isinstance(raw, (int, float, str, Decimal)):
            raise ValueError("must be a number")
        try:
            value = Decimal(str(raw))
        except InvalidOperation as exc:
            raise ValueError("must be a number") from exc
        if not value.is_finite():
            raise ValueError("must be a number")
        return value
    if kind == "BOOLEAN":
        if not isinstance(raw, bool):
            raise ValueError("must be true or false")
        return raw
    if kind == "DATE":
        try:
            return date.fromisoformat(str(raw))
        except ValueError as exc:
            raise ValueError("must be a date (YYYY-MM-DD)") from exc
    if kind == "ENUM":
        if raw not in (definition.allowed_values or []):
            raise ValueError(f"must be one of {definition.allowed_values}")
        return raw
    if not isinstance(raw, str) or len(raw) > MAX_TEXT_LENGTH:
        raise ValueError(f"must be text of at most {MAX_TEXT_LENGTH} characters")
    return raw


def _check_bounds(definition: RatingFactor, value: Any) -> str | None:
    if definition.type not in NUMERIC_TYPES:
        return None
    if definition.min is not None and value < definition.min:
        return f"must be at least {definition.min}"
    if definition.max is not None and value > definition.max:
        return f"must be at most {definition.max}"
    return None


def factors_to_json(values: dict[str, Any]) -> dict[str, Any]:
    """Serialise normalised factor values for storage in ``quotes.input_factors``."""
    out: dict[str, Any] = {}
    for key, value in values.items():
        if isinstance(value, Decimal):
            out[key] = int(value) if value == value.to_integral_value() else float(value)
        elif isinstance(value, date):
            out[key] = value.isoformat()
        else:
            out[key] = value
    return out
