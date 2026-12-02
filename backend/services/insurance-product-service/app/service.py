"""Business logic of the Insurance Product Service (SDD §3). Routers stay thin and call into here."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import Select, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.engine.conditions import ELIGIBILITY_OPERATORS, comparison_problem
from app.engine.factors import RatingFactor, factors_to_json, parse_rating_factors, resolve_factors
from app.engine.premium import (
    CoverageSpec,
    EligibilityRuleSpec,
    PremiumRuleSpec,
    Selection,
    VersionSpec,
    calculate_premium,
    check_eligibility,
    total_of,
    validate_selection,
)
from app.models import Coverage, EligibilityRule, PremiumRule, Product, ProductRequiredDocument, ProductVersion, Quote
from app.schemas import (
    CoverageItem,
    EligibilityRuleItem,
    EstimateRequest,
    PremiumRuleItem,
    RequiredDocumentItem,
    VersionPatch,
)
from insurance_shared.common import ApiError, conflict, field_error, not_found, unprocessable

PRODUCER = "product-service"


def today() -> date:
    # Ages and effective dates use the UTC calendar date (implementation assumption IA-15).
    return datetime.now(UTC).date()


def check_version(current: int, expected: int) -> None:
    if current != expected:
        raise conflict(
            "VERSION_CONFLICT",
            "This record was changed by someone else. Reload and try again.",
            [field_error("version", f"current version is {current}")],
        )


def ensure_draft(version: ProductVersion) -> None:
    if version.status != "DRAFT":
        raise conflict(
            "VERSION_NOT_EDITABLE", f"Version {version.version_no} is {version.status} and cannot be edited."
        )


# ---- loading ------------------------------------------------------------------------------------
def _with_children(stmt: Select[Any]) -> Select[Any]:
    return stmt.options(
        selectinload(ProductVersion.coverages),
        selectinload(ProductVersion.premium_rules),
        selectinload(ProductVersion.eligibility_rules),
        selectinload(ProductVersion.required_documents),
    )


async def get_product(
    session: AsyncSession, product_id: UUID, *, include_deleted: bool = False, lock: bool = False
) -> Product:
    stmt = select(Product).where(Product.id == product_id)
    if not include_deleted:
        stmt = stmt.where(Product.deleted_at.is_(None))
    if lock:
        stmt = stmt.with_for_update()
    product = await session.scalar(stmt)
    if product is None:
        raise not_found("product")
    return product


async def get_version(
    session: AsyncSession, version_id: UUID, *, product_id: UUID | None = None, lock: bool = False
) -> ProductVersion:
    stmt = _with_children(select(ProductVersion).where(ProductVersion.id == version_id))
    if product_id is not None:
        stmt = stmt.where(ProductVersion.product_id == product_id)
    if lock:
        stmt = stmt.with_for_update(of=ProductVersion)
    version: ProductVersion | None = await session.scalar(stmt.execution_options(populate_existing=True))
    if version is None:
        raise not_found("product_version", "Product version not found.")
    return version


async def current_version(session: AsyncSession, product: Product) -> ProductVersion | None:
    if product.current_version_id is None:
        return None
    return await get_version(session, product.current_version_id)


async def headers_by_id(session: AsyncSession, ids: set[UUID]) -> dict[UUID, ProductVersion]:
    if not ids:
        return {}
    rows = await session.scalars(select(ProductVersion).where(ProductVersion.id.in_(ids)))
    return {v.id: v for v in rows}


async def sellable(session: AsyncSession, product_id: UUID) -> tuple[Product, ProductVersion]:
    """The product and its published version, for estimates, eligibility and quotes.

    Never-published or deleted products are 404; products taken off sale are 409 PRODUCT_INACTIVE.
    """
    product = await get_product(session, product_id)
    if product.current_version_id is None:
        raise not_found("product")
    if product.status != "ACTIVE":
        raise conflict("PRODUCT_INACTIVE", "This product is not available for new quotes.")
    version = await get_version(session, product.current_version_id)
    return product, version


# ---- engine adapters ----------------------------------------------------------------------------
def version_spec(v: ProductVersion) -> VersionSpec:
    return VersionSpec(
        currency=v.currency,
        rating_factors=[RatingFactor.model_validate(f) for f in v.rating_factors],
        coverages=[
            CoverageSpec(
                c.id,
                c.code,
                c.name,
                c.is_mandatory,
                c.sum_insured_min,
                c.sum_insured_max,
                c.sum_insured_step,
                c.display_order,
            )
            for c in v.coverages
        ],
        premium_rules=[
            PremiumRuleSpec(
                r.id,
                r.rule_type,
                r.amount,
                r.description,
                r.coverage_id,
                r.priority,
                r.factor_key,
                r.operator,
                r.comparison_value,
                r.adjustment_method,
            )
            for r in v.premium_rules
        ],
        eligibility_rules=[
            EligibilityRuleSpec(
                r.id, r.factor_key, r.operator, r.comparison_value, r.failure_code, r.failure_message, r.priority
            )
            for r in v.eligibility_rules
        ],
    )


@dataclass
class Evaluation:
    factors: dict[str, Any]
    selections: list[Selection]
    eligibility: dict[str, Any]
    premium: dict[str, Any] | None


def resolve(spec: VersionSpec, body: EstimateRequest | Any) -> dict[str, Any]:
    applicant = body.applicant.model_dump() if body.applicant else None
    return resolve_factors(spec.rating_factors, body.factors, applicant, today())


def evaluate_eligibility(version: ProductVersion, body: Any) -> dict[str, Any]:
    spec = version_spec(version)
    return check_eligibility(spec, resolve(spec, body))


def evaluate(version: ProductVersion, body: EstimateRequest) -> Evaluation:
    """Validate inputs (422) → eligibility → premium (only when eligible)."""
    spec = version_spec(version)
    errors: list[dict[str, Any]] = []
    factors: dict[str, Any] = {}
    selections: list[Selection] = []
    try:
        factors = resolve(spec, body)
    except ApiError as exc:
        errors.extend(exc.details)
    try:
        selections = validate_selection(spec, [c.model_dump() for c in body.coverages])
    except ApiError as exc:
        errors.extend(exc.details)
    if errors:
        raise unprocessable(details=errors)
    eligibility = check_eligibility(spec, factors)
    premium = calculate_premium(spec, factors, selections) if eligibility["eligible"] else None
    return Evaluation(factors, selections, eligibility, premium)


# ---- quotes -------------------------------------------------------------------------------------
async def store_quote(
    session: AsyncSession,
    *,
    product: Product,
    version: ProductVersion,
    result: Evaluation,
    purpose: str,
    client_id: UUID | None,
    requested_by: UUID,
    requested_by_role: str,
    quote_id: UUID | None = None,
) -> Quote:
    if not result.eligibility["eligible"] or result.premium is None:
        raise unprocessable(
            "PRODUCT_NOT_ELIGIBLE", "The applicant is not eligible for this product.", result.eligibility["failures"]
        )
    quote = Quote(
        product_id=product.id,
        product_version_id=version.id,
        purpose=purpose,
        client_id=client_id,
        requested_by=requested_by,
        requested_by_role=requested_by_role,
        input_factors=factors_to_json(result.factors),
        selected_coverages=[
            {"coverage_id": str(s.coverage.id), "code": s.coverage.code, "sum_insured": float(s.sum_insured)}
            for s in result.selections
        ],
        premium_breakdown=result.premium,
        total_premium=total_of(result.premium),
        currency=version.currency,
        valid_until=datetime.now(UTC) + timedelta(days=version.quote_validity_days),
    )
    if quote_id is not None:
        quote.id = quote_id
    session.add(quote)
    await session.flush()
    await session.refresh(quote)
    return quote


async def accept_quote(
    session: AsyncSession, quote_id: UUID, reference_type: str, reference_id: UUID
) -> tuple[Quote, bool]:
    """Bind a quote; returns ``(quote, newly_accepted)``. Re-binding to the same reference is a no-op."""
    quote = await session.scalar(select(Quote).where(Quote.id == quote_id).with_for_update())
    if quote is None:
        raise not_found("quote")
    if quote.status == "ACCEPTED":
        if quote.accepted_reference_type == reference_type and quote.accepted_reference_id == reference_id:
            return quote, False
        raise conflict("QUOTE_ALREADY_ACCEPTED", "This quote was already used for another request.")
    if quote.valid_until <= datetime.now(UTC):
        raise conflict("QUOTE_EXPIRED", "This quote has expired. Request a new quote.")
    quote.status = "ACCEPTED"
    quote.accepted_reference_type = reference_type
    quote.accepted_reference_id = reference_id
    quote.accepted_at = datetime.now(UTC)
    await session.flush()
    await session.refresh(quote)
    return quote, True


# ---- admin: products ----------------------------------------------------------------------------
async def create_product(session: AsyncSession, body: Any, admin_id: UUID) -> tuple[Product, ProductVersion]:
    exists = await session.scalar(select(Product.id).where(Product.code == body.code, Product.deleted_at.is_(None)))
    if exists:
        raise conflict("PRODUCT_CODE_EXISTS", f"A product with code {body.code} already exists.")
    product = Product(
        code=body.code,
        name=body.name,
        line=body.line,
        short_description=body.short_description,
        created_by=admin_id,
    )
    session.add(product)
    await session.flush()
    draft = ProductVersion(product_id=product.id, version_no=1, currency=body.currency, created_by=admin_id)
    session.add(draft)
    try:
        await session.flush()
    except IntegrityError as exc:  # concurrent create with the same code
        raise conflict("PRODUCT_CODE_EXISTS", f"A product with code {body.code} already exists.") from exc
    await session.refresh(product)
    return product, await get_version(session, draft.id)


def bump(entity: Product | ProductVersion) -> None:
    entity.version = entity.version + 1


async def new_draft(session: AsyncSession, product: Product, copy_from: UUID | None, admin_id: UUID) -> ProductVersion:
    draft_exists = await session.scalar(
        select(ProductVersion.id).where(ProductVersion.product_id == product.id, ProductVersion.status == "DRAFT")
    )
    if draft_exists:
        raise conflict("DRAFT_ALREADY_EXISTS", "This product already has a draft version.")
    source_id = copy_from or product.current_version_id
    if source_id is None:
        raise conflict("NO_PUBLISHED_VERSION", "There is no published version to copy.")
    source = await get_version(session, source_id, product_id=product.id)
    next_no = (
        await session.scalar(select(func.max(ProductVersion.version_no)).where(ProductVersion.product_id == product.id))
        or 0
    ) + 1
    draft = ProductVersion(
        product_id=product.id,
        version_no=next_no,
        currency=source.currency,
        term_months=source.term_months,
        renewal_window_days=source.renewal_window_days,
        quote_validity_days=source.quote_validity_days,
        description=source.description,
        terms_text=source.terms_text,
        rating_factors=source.rating_factors,
        based_on_version_id=source.id,
        created_by=admin_id,
    )
    session.add(draft)
    await session.flush()  # the draft row must exist before the immutability trigger checks its children
    remap: dict[UUID, UUID] = {}
    for c in source.coverages:
        copy = Coverage(product_version_id=draft.id, **_coverage_values(c))
        session.add(copy)
        await session.flush()
        remap[c.id] = copy.id
    for r in source.premium_rules:
        session.add(
            PremiumRule(
                product_version_id=draft.id,
                coverage_id=remap.get(r.coverage_id) if r.coverage_id else None,
                rule_type=r.rule_type,
                priority=r.priority,
                factor_key=r.factor_key,
                operator=r.operator,
                comparison_value=r.comparison_value,
                adjustment_method=r.adjustment_method,
                amount=r.amount,
                description=r.description,
            )
        )
    for e in source.eligibility_rules:
        session.add(
            EligibilityRule(
                product_version_id=draft.id,
                factor_key=e.factor_key,
                operator=e.operator,
                comparison_value=e.comparison_value,
                failure_code=e.failure_code,
                failure_message=e.failure_message,
                priority=e.priority,
            )
        )
    for d in source.required_documents:
        session.add(
            ProductRequiredDocument(
                product_version_id=draft.id,
                document_type=d.document_type,
                is_mandatory=d.is_mandatory,
                description=d.description,
                max_files=d.max_files,
            )
        )
    await session.flush()
    return await get_version(session, draft.id)


def _coverage_values(c: Coverage | CoverageItem) -> dict[str, Any]:
    return {
        "code": c.code,
        "name": c.name,
        "description": c.description,
        "is_mandatory": c.is_mandatory,
        "sum_insured_min": c.sum_insured_min,
        "sum_insured_max": c.sum_insured_max,
        "sum_insured_step": c.sum_insured_step,
        "deductible_amount": c.deductible_amount,
        "waiting_period_days": c.waiting_period_days,
        "exclusions_text": c.exclusions_text,
        "display_order": c.display_order,
    }


# ---- admin: draft editing (PR-14 … PR-18) ------------------------------------------------------
def factors_of(version: ProductVersion) -> dict[str, RatingFactor]:
    return {f["key"]: RatingFactor.model_validate(f) for f in version.rating_factors}


def patch_header(version: ProductVersion, body: VersionPatch) -> list[str]:
    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    if "rating_factors" in changes:
        parsed = parse_rating_factors(changes["rating_factors"])
        keys = {f.key for f in parsed}
        used = {r.factor_key for r in version.premium_rules if r.factor_key} | {
            r.factor_key for r in version.eligibility_rules
        }
        missing = sorted(used - keys)
        if missing:
            raise unprocessable(
                "FACTOR_IN_USE",
                "A rating factor that rules still use cannot be removed.",
                [field_error("rating_factors", f"'{k}' is used by a rule") for k in missing],
            )
        changes["rating_factors"] = [f.as_json() for f in parsed]
    if "currency" in changes and changes["currency"] is None:
        raise unprocessable(details=[field_error("currency", "cannot be empty")])
    if "quote_validity_days" in changes and changes["quote_validity_days"] is None:
        raise unprocessable(details=[field_error("quote_validity_days", "cannot be empty")])
    changed = [k for k, v in changes.items() if getattr(version, k) != v]
    for key in changed:
        setattr(version, key, changes[key])
    return sorted(changed)


async def replace_coverages(
    session: AsyncSession, version: ProductVersion, items: list[CoverageItem]
) -> dict[str, Any]:
    errors: list[dict[str, Any]] = []
    if not items:
        errors.append(field_error("items", "at least one coverage is required"))
    codes = [i.code for i in items]
    for code in sorted({c for c in codes if codes.count(c) > 1}):
        errors.append(field_error("items", f"duplicate coverage code '{code}'"))
    for index, item in enumerate(items):
        if item.sum_insured_max < item.sum_insured_min:
            errors.append(field_error(f"items[{index}].sum_insured_max", "must be at least sum_insured_min"))
    if errors:
        raise unprocessable(details=errors)
    existing = {c.code: c for c in version.coverages}
    referenced = {r.coverage_id for r in version.premium_rules if r.coverage_id}
    removed = [c for code, c in existing.items() if code not in codes]
    in_use = sorted(c.code for c in removed if c.id in referenced)
    if in_use:
        raise unprocessable(
            "COVERAGE_IN_USE",
            "A coverage that premium rules still use cannot be removed.",
            [field_error("items", f"coverage '{code}' is used by a premium rule") for code in in_use],
        )
    # Coverages are matched by code so premium rules keep pointing at the same rows.
    for c in removed:
        await session.delete(c)
    for item in items:
        if item.code in existing:
            row = existing[item.code]
            for key, value in _coverage_values(item).items():
                setattr(row, key, value)
        else:
            session.add(Coverage(product_version_id=version.id, **_coverage_values(item)))
    await session.flush()
    return {"before": len(existing), "after": len(items), "removed": sorted(c.code for c in removed)}


def _rule_shape_errors(index: int, item: PremiumRuleItem, factors: dict[str, RatingFactor]) -> list[dict[str, Any]]:
    prefix = f"items[{index}]"
    errors: list[dict[str, Any]] = []
    kind = item.rule_type
    if kind in ("BASE_RATE", "FIXED_BASE"):
        if not item.coverage_code:
            errors.append(field_error(f"{prefix}.coverage_code", f"{kind} needs a coverage"))
        if item.factor_key or item.operator or item.adjustment_method or item.comparison_value is not None:
            errors.append(field_error(prefix, f"{kind} takes no condition or adjustment method"))
    elif kind == "ADJUSTMENT":
        if not (item.factor_key and item.operator and item.adjustment_method) or item.comparison_value is None:
            errors.append(
                field_error(prefix, "ADJUSTMENT needs factor_key, operator, comparison_value and adjustment_method")
            )
    else:
        if item.coverage_code or item.factor_key or item.operator or item.adjustment_method:
            errors.append(field_error(prefix, f"{kind} applies to the whole product and takes no condition"))
    if kind == "ADJUSTMENT" and item.adjustment_method == "MULTIPLY" and item.amount <= 0:
        errors.append(field_error(f"{prefix}.amount", "a MULTIPLY factor must be greater than 0"))
    elif not (kind == "ADJUSTMENT" and item.adjustment_method == "ADD") and item.amount < 0:
        errors.append(field_error(f"{prefix}.amount", "must not be negative"))
    if kind == "TAX_PERCENT" and item.amount > 1:
        errors.append(field_error(f"{prefix}.amount", "a tax rate is a fraction (0.18 = 18%) and must be at most 1"))
    if item.factor_key:
        factor = factors.get(item.factor_key)
        if factor is None:
            errors.append(field_error(f"{prefix}.factor_key", f"'{item.factor_key}' is not a rating factor"))
        elif item.operator:
            problem = comparison_problem(item.operator, item.comparison_value, factor)
            if problem:
                errors.append(field_error(f"{prefix}.comparison_value", problem))
    return errors


async def replace_premium_rules(
    session: AsyncSession, version: ProductVersion, items: list[PremiumRuleItem]
) -> dict[str, Any]:
    factors = factors_of(version)
    coverage_ids = {c.code: c.id for c in version.coverages}
    errors: list[dict[str, Any]] = []
    for index, item in enumerate(items):
        errors.extend(_rule_shape_errors(index, item, factors))
        if item.coverage_code and item.coverage_code not in coverage_ids:
            errors.append(field_error(f"items[{index}].coverage_code", f"unknown coverage '{item.coverage_code}'"))
    bases = Counter(i.coverage_code for i in items if i.rule_type in ("BASE_RATE", "FIXED_BASE"))
    for code, count in sorted(bases.items(), key=lambda kv: str(kv[0])):
        if count > 1:
            errors.append(field_error("items", f"coverage '{code}' has more than one base rule"))
    if sum(1 for i in items if i.rule_type == "MINIMUM_PREMIUM") > 1:
        errors.append(field_error("items", "only one MINIMUM_PREMIUM rule is allowed"))
    if errors:
        raise unprocessable(details=errors)
    before = len(version.premium_rules)
    version.premium_rules.clear()
    await session.flush()
    for item in items:
        version.premium_rules.append(
            PremiumRule(
                product_version_id=version.id,
                coverage_id=coverage_ids[item.coverage_code] if item.coverage_code else None,
                rule_type=item.rule_type,
                priority=item.priority,
                factor_key=item.factor_key,
                operator=item.operator,
                comparison_value=item.comparison_value,
                adjustment_method=item.adjustment_method,
                amount=item.amount,
                description=item.description,
            )
        )
    await session.flush()
    return {"before": before, "after": len(items)}


async def replace_eligibility_rules(
    session: AsyncSession, version: ProductVersion, items: list[EligibilityRuleItem]
) -> dict[str, Any]:
    factors = factors_of(version)
    errors: list[dict[str, Any]] = []
    for index, item in enumerate(items):
        factor = factors.get(item.factor_key)
        if factor is None:
            errors.append(field_error(f"items[{index}].factor_key", f"'{item.factor_key}' is not a rating factor"))
        elif item.operator in ELIGIBILITY_OPERATORS:
            problem = comparison_problem(item.operator, item.comparison_value, factor)
            if problem:
                errors.append(field_error(f"items[{index}].comparison_value", problem))
    codes = [i.failure_code for i in items]
    for code in sorted({c for c in codes if codes.count(c) > 1}):
        errors.append(field_error("items", f"duplicate failure_code '{code}'"))
    if errors:
        raise unprocessable(details=errors)
    before = len(version.eligibility_rules)
    version.eligibility_rules.clear()
    await session.flush()
    for item in items:
        version.eligibility_rules.append(EligibilityRule(product_version_id=version.id, **item.model_dump()))
    await session.flush()
    return {"before": before, "after": len(items)}


async def replace_required_documents(
    session: AsyncSession, version: ProductVersion, items: list[RequiredDocumentItem]
) -> dict[str, Any]:
    types = [i.document_type for i in items]
    duplicates = sorted({t for t in types if types.count(t) > 1})
    if duplicates:
        raise unprocessable(details=[field_error("items", f"duplicate document_type '{t}'") for t in duplicates])
    before = len(version.required_documents)
    version.required_documents.clear()
    await session.flush()
    for item in items:
        version.required_documents.append(ProductRequiredDocument(product_version_id=version.id, **item.model_dump()))
    await session.flush()
    return {"before": before, "after": len(items)}


# ---- publish readiness and publishing (PR-19, PR-20) -------------------------------------------
def readiness_issues(version: ProductVersion, *, allow_no_documents: bool = False) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []

    def issue(code: str, message: str) -> None:
        issues.append({"code": code, "message": message})

    if version.term_months is None:
        issue("MISSING_TERM", "Set the policy term (term_months).")
    if not version.coverages:
        issue("NO_COVERAGES", "Add at least one coverage.")
    elif not any(c.is_mandatory for c in version.coverages):
        issue("NO_MANDATORY_COVERAGE", "Mark at least one coverage as mandatory.")
    for c in version.coverages:
        bases = [
            r for r in version.premium_rules if r.coverage_id == c.id and r.rule_type in ("BASE_RATE", "FIXED_BASE")
        ]
        if len(bases) != 1:
            issue("MISSING_BASE_RULE", f"Coverage {c.code} has no BASE_RATE or FIXED_BASE rule.")
    factor_keys = {f["key"] for f in version.rating_factors}
    for key in sorted(
        {r.factor_key for r in version.premium_rules if r.factor_key}
        | {r.factor_key for r in version.eligibility_rules}
    ):
        if key not in factor_keys:
            issue("UNKNOWN_FACTOR", f"A rule uses '{key}', which is not a rating factor of this version.")
    if not version.required_documents and not allow_no_documents:
        issue("NO_REQUIRED_DOCUMENTS", "Define required documents, or confirm that none are needed.")
    return issues


async def publish(
    session: AsyncSession,
    product: Product,
    version: ProductVersion,
    effective_from: date | None,
    admin_id: UUID,
    *,
    allow_no_documents: bool,
) -> ProductVersion | None:
    """Publish ``version``; returns the version that was retired, if any."""
    issues = readiness_issues(version, allow_no_documents=allow_no_documents)
    if issues:
        raise unprocessable("VERSION_NOT_READY", "This version is not ready to publish.", issues)
    now = datetime.now(UTC)
    retired: ProductVersion | None = None
    if product.current_version_id and product.current_version_id != version.id:
        retired = await session.scalar(
            select(ProductVersion).where(ProductVersion.id == product.current_version_id).with_for_update()
        )
        if retired is not None and retired.status == "PUBLISHED":
            retired.status = "RETIRED"
            retired.retired_at = now
            bump(retired)
            await session.flush()  # free the one-published-version slot before publishing
    version.status = "PUBLISHED"
    version.published_at = now
    version.published_by = admin_id
    version.effective_from = effective_from or today()
    bump(version)
    product.current_version_id = version.id
    bump(product)
    await session.flush()
    return retired


# ---- reads for lists and stats ------------------------------------------------------------------
async def stats(session: AsyncSession) -> dict[str, Any]:
    by_status = dict(
        (
            await session.execute(
                select(Product.status, func.count()).where(Product.deleted_at.is_(None)).group_by(Product.status)
            )
        ).all()
    )
    since = datetime.now(UTC) - timedelta(days=30)
    day = func.date(func.timezone("UTC", Quote.created_at))
    per_day = (
        await session.execute(select(day, func.count()).where(Quote.created_at >= since).group_by(day).order_by(day))
    ).all()
    per_product = (
        await session.execute(
            select(
                Product.id,
                Product.name,
                func.count(Quote.id),
                func.count(Quote.id).filter(Quote.status == "ACCEPTED"),
            )
            .join(Quote, Quote.product_id == Product.id)
            .group_by(Product.id, Product.name)
            .order_by(func.count(Quote.id).desc(), Product.name)
        )
    ).all()
    return {
        "products_by_status": {s: int(by_status.get(s, 0)) for s in ("DRAFT", "ACTIVE", "INACTIVE")},
        "quotes_last_30_days": [{"date": d.isoformat(), "count": int(n)} for d, n in per_day],
        "quotes_by_product": [
            {"product_id": str(pid), "name": name, "count": int(n), "accepted": int(a)}
            for pid, name, n, a in per_product
        ],
    }
