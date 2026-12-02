"""Pagination and sorting conventions (SDD §1.5.2)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from fastapi import Query
from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from insurance_shared.common.errors import ApiError, field_error

MAX_PAGE_SIZE = 100


@dataclass(frozen=True)
class PageParams:
    page: int
    page_size: int

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


def page_params(
    page: int = Query(1, ge=1, description="1-based page number"),
    page_size: int = Query(20, ge=1, le=MAX_PAGE_SIZE, description="Items per page (max 100)"),
) -> PageParams:
    return PageParams(page=page, page_size=page_size)


def parse_sort(sort: str | None, allowed: Mapping[str, Any], default: str) -> list[Any]:
    """Translate ``?sort=-created_at,status`` into SQLAlchemy order-by clauses.

    ``allowed`` maps public field names to columns. Unknown fields → 400 INVALID_SORT_FIELD.
    """
    spec = sort or default
    clauses: list[Any] = []
    for raw in [s.strip() for s in spec.split(",") if s.strip()]:
        desc = raw.startswith("-")
        name = raw[1:] if desc else raw
        if name not in allowed:
            raise ApiError(
                400,
                "INVALID_SORT_FIELD",
                f"Cannot sort by '{name}'.",
                [field_error("sort", f"allowed: {', '.join(sorted(allowed))}")],
            )
        col = allowed[name]
        clauses.append(col.desc() if desc else col.asc())
    return clauses


async def paginate(session: AsyncSession, stmt: Select[Any], params: PageParams) -> tuple[list[Any], int]:
    """Run ``stmt`` with limit/offset and return ``(rows, total)``."""
    total = await session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    rows = (await session.execute(stmt.limit(params.page_size).offset(params.offset))).scalars().all()
    return list(rows), int(total or 0)


def page_response(items: list[Any], params: PageParams, total: int) -> dict[str, Any]:
    return {"items": items, "page": params.page, "page_size": params.page_size, "total": total}
