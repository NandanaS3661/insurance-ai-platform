"""ORM mappings for product_db (SDD §3.7). The schema itself is created by the SQL migrations."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import CHAR, NUMERIC, TIMESTAMP, Boolean, Date, ForeignKey, Integer, MetaData, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from insurance_shared.common.db import NAMING_CONVENTION


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


TS = TIMESTAMP(timezone=True)
MONEY: NUMERIC[Decimal] = NUMERIC(14, 2)


class Product(Base):
    __tablename__ = "products"

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    code: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    line: Mapped[str] = mapped_column(Text)
    short_description: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=text("'DRAFT'"))
    current_version_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("product_versions.id", use_alter=True, name="fk_products_current_version")
    )
    status_reason: Mapped[str | None] = mapped_column(Text)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    created_by: Mapped[UUID]
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=text("now()"))
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=text("now()"))
    deleted_at: Mapped[datetime | None] = mapped_column(TS)

    current_version: Mapped[ProductVersion | None] = relationship(
        foreign_keys=[current_version_id], lazy="raise", post_update=True
    )


class ProductVersion(Base):
    __tablename__ = "product_versions"

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    product_id: Mapped[UUID] = mapped_column(ForeignKey("products.id"))
    version_no: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(Text, server_default=text("'DRAFT'"))
    currency: Mapped[str] = mapped_column(CHAR(3), server_default=text("'INR'"))
    term_months: Mapped[int | None] = mapped_column(Integer)
    renewal_window_days: Mapped[int | None] = mapped_column(Integer)
    quote_validity_days: Mapped[int] = mapped_column(Integer, server_default=text("30"))
    description: Mapped[str | None] = mapped_column(Text)
    terms_text: Mapped[str | None] = mapped_column(Text)
    rating_factors: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    effective_from: Mapped[date | None] = mapped_column(Date)
    based_on_version_id: Mapped[UUID | None] = mapped_column(ForeignKey("product_versions.id"))
    published_at: Mapped[datetime | None] = mapped_column(TS)
    published_by: Mapped[UUID | None]
    retired_at: Mapped[datetime | None] = mapped_column(TS)
    created_by: Mapped[UUID]
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=text("now()"))
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=text("now()"))

    coverages: Mapped[list[Coverage]] = relationship(
        order_by="(Coverage.display_order, Coverage.code)", lazy="raise", cascade="all, delete-orphan"
    )
    premium_rules: Mapped[list[PremiumRule]] = relationship(
        order_by="(PremiumRule.priority, PremiumRule.id)", lazy="raise", cascade="all, delete-orphan"
    )
    eligibility_rules: Mapped[list[EligibilityRule]] = relationship(
        order_by="(EligibilityRule.priority, EligibilityRule.id)", lazy="raise", cascade="all, delete-orphan"
    )
    required_documents: Mapped[list[ProductRequiredDocument]] = relationship(
        order_by="ProductRequiredDocument.document_type", lazy="raise", cascade="all, delete-orphan"
    )


class Coverage(Base):
    __tablename__ = "coverages"

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    product_version_id: Mapped[UUID] = mapped_column(ForeignKey("product_versions.id", ondelete="CASCADE"))
    code: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    is_mandatory: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    sum_insured_min: Mapped[Decimal] = mapped_column(MONEY)
    sum_insured_max: Mapped[Decimal] = mapped_column(MONEY)
    sum_insured_step: Mapped[Decimal] = mapped_column(MONEY)
    deductible_amount: Mapped[Decimal | None] = mapped_column(MONEY)
    waiting_period_days: Mapped[int | None] = mapped_column(Integer)
    exclusions_text: Mapped[str | None] = mapped_column(Text)
    display_order: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=text("now()"))
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=text("now()"))


class PremiumRule(Base):
    __tablename__ = "premium_rules"

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    product_version_id: Mapped[UUID] = mapped_column(ForeignKey("product_versions.id", ondelete="CASCADE"))
    coverage_id: Mapped[UUID | None] = mapped_column(ForeignKey("coverages.id", ondelete="CASCADE"))
    rule_type: Mapped[str] = mapped_column(Text)
    priority: Mapped[int] = mapped_column(Integer, server_default=text("100"))
    factor_key: Mapped[str | None] = mapped_column(Text)
    operator: Mapped[str | None] = mapped_column(Text)
    comparison_value: Mapped[Any | None] = mapped_column(JSONB)
    adjustment_method: Mapped[str | None] = mapped_column(Text)
    amount: Mapped[Decimal] = mapped_column(NUMERIC(18, 8))
    description: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=text("now()"))
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=text("now()"))


class EligibilityRule(Base):
    __tablename__ = "eligibility_rules"

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    product_version_id: Mapped[UUID] = mapped_column(ForeignKey("product_versions.id", ondelete="CASCADE"))
    factor_key: Mapped[str] = mapped_column(Text)
    operator: Mapped[str] = mapped_column(Text)
    comparison_value: Mapped[Any] = mapped_column(JSONB)
    failure_code: Mapped[str] = mapped_column(Text)
    failure_message: Mapped[str] = mapped_column(Text)
    priority: Mapped[int] = mapped_column(Integer, server_default=text("100"))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=text("now()"))
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=text("now()"))


class ProductRequiredDocument(Base):
    __tablename__ = "product_required_documents"

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    product_version_id: Mapped[UUID] = mapped_column(ForeignKey("product_versions.id", ondelete="CASCADE"))
    document_type: Mapped[str] = mapped_column(Text)
    is_mandatory: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    description: Mapped[str] = mapped_column(Text)
    max_files: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=text("now()"))
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=text("now()"))


class Quote(Base):
    __tablename__ = "quotes"

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    quote_number: Mapped[str] = mapped_column(
        Text,
        server_default=text(
            "('Q-' || to_char(now() AT TIME ZONE 'UTC','YYYY') || '-' "
            "|| lpad(nextval('quote_number_seq')::text, 7, '0'))"
        ),
    )
    product_id: Mapped[UUID] = mapped_column(ForeignKey("products.id"))
    product_version_id: Mapped[UUID] = mapped_column(ForeignKey("product_versions.id"))
    purpose: Mapped[str] = mapped_column(Text)
    client_id: Mapped[UUID | None]
    requested_by: Mapped[UUID]
    requested_by_role: Mapped[str] = mapped_column(Text)
    input_factors: Mapped[dict[str, Any]] = mapped_column(JSONB)
    selected_coverages: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    premium_breakdown: Mapped[dict[str, Any]] = mapped_column(JSONB)
    total_premium: Mapped[Decimal] = mapped_column(MONEY)
    currency: Mapped[str] = mapped_column(CHAR(3))
    status: Mapped[str] = mapped_column(Text, server_default=text("'ISSUED'"))
    valid_until: Mapped[datetime] = mapped_column(TS)
    accepted_reference_type: Mapped[str | None] = mapped_column(Text)
    accepted_reference_id: Mapped[UUID | None]
    accepted_at: Mapped[datetime | None] = mapped_column(TS)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=text("now()"))
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=text("now()"))
