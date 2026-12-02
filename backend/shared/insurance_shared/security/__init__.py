"""Authentication and authorization helpers (SDD §12)."""

from insurance_shared.security.deps import (
    ALL_USERS,
    optional_principal,
    public_endpoint,
    require_roles,
    require_scope,
)
from insurance_shared.security.jwt import JwtVerifier, Principal
from insurance_shared.security.service_tokens import ServiceTokenProvider

__all__ = [
    "ALL_USERS",
    "JwtVerifier",
    "Principal",
    "ServiceTokenProvider",
    "optional_principal",
    "public_endpoint",
    "require_roles",
    "require_scope",
]
