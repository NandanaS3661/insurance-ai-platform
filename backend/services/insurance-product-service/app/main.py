"""Insurance Product Service — application factory.

Run with: ``uvicorn app.main:create_app --factory``.
"""

from fastapi import FastAPI

from app.api import internal, products, quotes
from app.config import Settings
from insurance_shared.common import audit_router, create_service_app


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    return create_service_app(
        settings,
        title="Insurance Product Service",
        routers=[
            audit_router("/api/v1/products"),  # before /products/{product_id}
            products.router,
            quotes.router,
            internal.router,
        ],
    )
