"""Identity and User Service configuration (environment variables only)."""

from pydantic import Field

from insurance_shared.common import ServiceSettings


class Settings(ServiceSettings):
    service_name: str = "identity-service"

    # RS256 signing key (SDD §12.1). The private key never leaves this service.
    jwt_private_key_file: str
    jwt_key_id: str = "identity-key-1"
    access_token_ttl_s: int = 900  # 15 min
    refresh_token_ttl_s: int = 7 * 24 * 3600  # 7 days
    service_token_ttl_s: int = 300  # 5 min
    refresh_reuse_grace_s: int = 10  # concurrent tabs (SDD ID-03)

    # Login protection (SDD §12.1)
    max_failed_logins: int = 5
    lockout_minutes: int = 15
    registrations_per_ip_per_hour: int = 5
    # HMAC key for hashing client IPs in audit metadata (never store raw IPs)
    ip_hash_secret: str = Field(default="", description="Set IDENTITY_IP_HASH_SECRET in production")

    # Refresh cookie (SDD §1.5.4). Secure cookies are accepted by browsers on http://localhost.
    refresh_cookie_name: str = "refresh_token"
    refresh_cookie_path: str = "/api/v1/auth"
    refresh_cookie_secure: bool = True

    # Client-credentials secrets of the services that call others (SDD §12.2)
    agent_service_client_secret: str = ""
    application_service_client_secret: str = ""
    policy_claims_service_client_secret: str = ""
