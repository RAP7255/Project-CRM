import os
from dataclasses import dataclass
from functools import lru_cache

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    app_name: str = os.getenv("APP_NAME", "AI CRM API")
    environment: str = os.getenv("ENVIRONMENT", "development")
    api_prefix: str = "/api/v1"
    frontend_url: str = os.getenv("FRONTEND_URL", "http://localhost:3000")
    secret_key: str = os.getenv(
        "SECRET_KEY", "development-secret-key-change-before-production-2026"
    )
    access_token_expire_minutes: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "60"))
    refresh_token_expire_days: int = int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "30"))
    allow_public_registration: bool = os.getenv("ALLOW_PUBLIC_REGISTRATION", "false").lower() == "true"
    invite_expire_hours: int = int(os.getenv("INVITE_EXPIRE_HOURS", "72"))
    max_failed_logins: int = int(os.getenv("MAX_FAILED_LOGINS", "5"))
    lockout_minutes: int = int(os.getenv("LOCKOUT_MINUTES", "15"))
    rate_limit_per_minute: int = int(os.getenv("RATE_LIMIT_PER_MINUTE", "120"))
    cookie_secure: bool = os.getenv("COOKIE_SECURE", "false").lower() == "true"
    cookie_domain: str | None = os.getenv("COOKIE_DOMAIN") or None
    attachment_dir: str = os.getenv("ATTACHMENT_DIR", "./uploads")
    attachment_max_mb: int = int(os.getenv("ATTACHMENT_MAX_MB", "10"))
    monthly_revenue_target: float = float(os.getenv("MONTHLY_REVENUE_TARGET", "1000000"))
    # Optional external AI. The CRM works without a provider by using built-in rules.
    ai_provider: str = os.getenv("AI_PROVIDER", "none")
    ai_model: str = os.getenv("AI_MODEL", "")
    ai_api_key: str = os.getenv("AI_API_KEY", "")
    ai_base_url: str = os.getenv("AI_BASE_URL", "")
    ai_timeout_seconds: int = int(os.getenv("AI_TIMEOUT_SECONDS", "20"))
    enable_scheduler: bool = os.getenv(
        "ENABLE_SCHEDULER", "false" if os.getenv("ENVIRONMENT", "development") == "testing" else "true"
    ).lower() == "true"


@lru_cache
def get_settings() -> Settings:
    return Settings()
