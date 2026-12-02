"""AI Assistance Service configuration (environment variables only)."""

from insurance_shared.common import ServiceSettings


class Settings(ServiceSettings):
    service_name: str = "ai-service"
