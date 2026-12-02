"""Idempotent synthetic seed data (SDD §3.9). Refuses to run unless DATA_MODE=SYNTHETIC.

Usage: ``python -m app.seed`` (docker: ``docker compose exec insurance-product-service python -m app.seed``).
All rates and criteria are DEMO PLACEHOLDERS, not business rules [PENDING D-02, D-03].
"""

from __future__ import annotations

import asyncio
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select

from app import service
from app.config import Settings
from app.models import Coverage, EligibilityRule, PremiumRule, Product, ProductRequiredDocument, ProductVersion, Quote
from app.schemas import EstimateRequest
from insurance_shared.common import Database

ADMIN_ID = UUID("0b6f6c8e-1f1a-4c1e-9f55-1c2a3b4c5d01")
CLIENT_ID = UUID("0b6f6c8e-1f1a-4c1e-9f55-1c2a3b4c5d03")
PRODUCT_ID = UUID("7a1d0c1e-0000-4000-8000-000000000001")
VERSION_ID = UUID("7a1d0c1e-0000-4000-8000-0000000000a1")
COVERAGE_ID = UUID("7a1d0c1e-0000-4000-8000-0000000000c1")
QUOTE_ID = UUID("7a1d0c1e-0000-4000-8000-0000000000f1")

RATING_FACTORS = [
    {
        "key": "applicant_age",
        "label": "Age of applicant (years)",
        "type": "INTEGER",
        "required": True,
        "min": 0,
        "max": 120,
        "derived_from": "applicant.date_of_birth",
    },
    {"key": "tobacco_user", "label": "Uses tobacco", "type": "BOOLEAN", "required": True},
]


async def seed(settings: Settings) -> list[str]:
    if settings.data_mode != "SYNTHETIC":
        raise SystemExit("Refusing to seed demo products: DATA_MODE is not SYNTHETIC")
    db = Database(settings.database_url)
    created: list[str] = []
    try:
        async with db.sessionmaker() as session:
            if await session.scalar(select(Product.id).where(Product.id == PRODUCT_ID)) is None:
                product = Product(
                    id=PRODUCT_ID,
                    code="DEMO-HLTH-BASIC",
                    name="Demo Health Basic",
                    line="HEALTH",
                    short_description="Placeholder health product for development and testing.",
                    created_by=ADMIN_ID,
                )
                session.add(product)
                await session.flush()
                session.add(
                    ProductVersion(
                        id=VERSION_ID,
                        product_id=PRODUCT_ID,
                        version_no=1,
                        currency="INR",
                        term_months=12,
                        renewal_window_days=30,
                        description="Demo version 1",
                        rating_factors=RATING_FACTORS,
                        created_by=ADMIN_ID,
                    )
                )
                await session.flush()
                session.add(
                    Coverage(
                        id=COVERAGE_ID,
                        product_version_id=VERSION_ID,
                        code="HOSPITALISATION",
                        name="Hospitalisation (demo)",
                        description="Placeholder coverage for in-patient expenses.",
                        is_mandatory=True,
                        sum_insured_min=Decimal(100000),
                        sum_insured_max=Decimal(1000000),
                        sum_insured_step=Decimal(50000),
                        display_order=1,
                    )
                )
                await session.flush()
                session.add_all(
                    [
                        PremiumRule(
                            product_version_id=VERSION_ID,
                            coverage_id=COVERAGE_ID,
                            rule_type="BASE_RATE",
                            priority=10,
                            amount=Decimal("0.0150"),
                            description="DEMO base rate 1.5% of sum insured",
                        ),
                        PremiumRule(
                            product_version_id=VERSION_ID,
                            coverage_id=COVERAGE_ID,
                            rule_type="ADJUSTMENT",
                            priority=20,
                            factor_key="tobacco_user",
                            operator="EQ",
                            comparison_value=True,
                            adjustment_method="MULTIPLY",
                            amount=Decimal("1.25"),
                            description="DEMO tobacco loading x1.25",
                        ),
                        PremiumRule(
                            product_version_id=VERSION_ID,
                            rule_type="MINIMUM_PREMIUM",
                            priority=90,
                            amount=Decimal(2000),
                            description="DEMO minimum premium",
                        ),
                        EligibilityRule(
                            product_version_id=VERSION_ID,
                            factor_key="applicant_age",
                            operator="BETWEEN",
                            comparison_value=[18, 65],
                            failure_code="AGE_OUT_OF_RANGE",
                            failure_message="Applicant age must be between 18 and 65 (demo rule).",
                        ),
                        ProductRequiredDocument(
                            product_version_id=VERSION_ID,
                            document_type="IDENTITY_PROOF",
                            description="Any government-issued photo ID (demo)",
                        ),
                        ProductRequiredDocument(
                            product_version_id=VERSION_ID,
                            document_type="AGE_PROOF",
                            description="Proof of date of birth (demo)",
                        ),
                    ]
                )
                await session.flush()
                version = await service.get_version(session, VERSION_ID)
                await service.publish(session, product, version, None, ADMIN_ID, allow_no_documents=False)
                product.status = "ACTIVE"
                created.append("product DEMO-HLTH-BASIC (published v1, ACTIVE)")

            if await session.scalar(select(Quote.id).where(Quote.id == QUOTE_ID)) is None:
                product = await service.get_product(session, PRODUCT_ID)
                version = await service.get_version(session, VERSION_ID)
                request = EstimateRequest.model_validate(
                    {
                        "factors": {"applicant_age": 36, "tobacco_user": False},
                        "coverages": [{"coverage_code": "HOSPITALISATION", "sum_insured": 500000}],
                    }
                )
                result = service.evaluate(version, request)
                await service.store_quote(
                    session,
                    product=product,
                    version=version,
                    result=result,
                    purpose="ESTIMATE",
                    client_id=CLIENT_ID,
                    requested_by=CLIENT_ID,
                    requested_by_role="CLIENT",
                    quote_id=QUOTE_ID,  # the SDD sample id, so other services' demo data can refer to it
                )
                created.append("demo quote for client.arjun")
            await session.commit()
    finally:
        await db.dispose()
    return created


def main() -> None:
    created = asyncio.run(seed(Settings()))
    print(f"Seeded: {'; '.join(created) if created else 'already present'}")


if __name__ == "__main__":
    main()
