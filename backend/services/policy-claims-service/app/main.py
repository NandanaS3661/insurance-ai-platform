"""Policy and Claims Service — application factory.

Run with: ``uvicorn app.main:create_app --factory``.
"""

from fastapi import FastAPI

from app.config import Settings
from insurance_shared.common import create_service_app


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    return create_service_app(settings, title="Policy and Claims Service", routers=[])
