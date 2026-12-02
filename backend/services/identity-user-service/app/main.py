"""Identity and User Service — application factory.

Run with: ``uvicorn app.main:create_app --factory``.
"""

from fastapi import FastAPI

from app.api import auth, internal, jwks, users
from app.config import Settings
from app.keys import load_signing_key
from insurance_shared.common import audit_router, create_service_app
from insurance_shared.security import JwtVerifier


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    signing_key = load_signing_key(settings.jwt_private_key_file, settings.jwt_key_id)
    # Identity verifies tokens with its own public key (no JWKS round-trip to itself).
    verifier = JwtVerifier(settings.jwt_issuer, settings.jwt_audience, static_jwks=signing_key.jwks)
    app = create_service_app(
        settings,
        title="Identity and User Service",
        routers=[
            jwks.router,
            auth.router,
            auth.internal,
            audit_router("/api/v1/users"),  # before /users/{user_id}
            users.router,
            internal.router,
        ],
        jwt_verifier=verifier,
    )
    app.state.signing_key = signing_key
    return app
