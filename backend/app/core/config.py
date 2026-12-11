import os
from dataclasses import dataclass
from functools import lru_cache

from dotenv import load_dotenv

load_dotenv()


def _bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, "true" if default else "false").strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    app_name: str = os.getenv("APP_NAME", "AI CRM API")
    environment: str = os.getenv("ENVIRONMENT", "development")
    api_prefix: str = "/api/v1"
    frontend_url: str = os.getenv("FRONTEND_URL", "http://localhost:3000")
    cors_origins: str = os.getenv("CORS_ORIGINS", "")
    secret_key: str = os.getenv(
        "SECRET_KEY", "development-secret-key-change-before-production-2026"
    )
    access_token_expire_minutes: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "30"))
    refresh_token_expire_days: int = int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "30"))
    allow_public_registration: bool = os.getenv("ALLOW_PUBLIC_REGISTRATION", "false").lower() == "true"
    invite_expire_hours: int = int(os.getenv("INVITE_EXPIRE_HOURS", "72"))
    password_reset_expire_minutes: int = int(os.getenv("PASSWORD_RESET_EXPIRE_MINUTES", "60"))
    max_failed_logins: int = int(os.getenv("MAX_FAILED_LOGINS", "5"))
    lockout_minutes: int = int(os.getenv("LOCKOUT_MINUTES", "15"))
    rate_limit_per_minute: int = int(os.getenv("RATE_LIMIT_PER_MINUTE", "120"))
    auth_rate_limit_per_minute: int = int(os.getenv("AUTH_RATE_LIMIT_PER_MINUTE", "10"))
    rate_limit_window_seconds: int = int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60"))
    trust_proxy_headers: bool = _bool("TRUST_PROXY_HEADERS", False)
    security_headers_enabled: bool = _bool("SECURITY_HEADERS_ENABLED", True)
    hsts_seconds: int = int(os.getenv("HSTS_SECONDS", "31536000"))
    docs_enabled: bool = _bool("DOCS_ENABLED", os.getenv("ENVIRONMENT", "development").lower() != "production")
    password_min_length: int = int(os.getenv("PASSWORD_MIN_LENGTH", "8"))
    password_require_complexity: bool = _bool("PASSWORD_REQUIRE_COMPLEXITY", False)
    db_pool_size: int = int(os.getenv("DB_POOL_SIZE", "10"))
    db_max_overflow: int = int(os.getenv("DB_MAX_OVERFLOW", "20"))
    db_pool_timeout: int = int(os.getenv("DB_POOL_TIMEOUT", "30"))
    db_pool_recycle: int = int(os.getenv("DB_POOL_RECYCLE", "1800"))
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
    enable_email_worker: bool = os.getenv(
        "ENABLE_EMAIL_WORKER", "false" if os.getenv("ENVIRONMENT", "development") == "testing" else "true"
    ).lower() == "true"
    email_outbox_interval_seconds: int = int(os.getenv("EMAIL_OUTBOX_INTERVAL_SECONDS", "30"))
    # Outgoing email. Leave SMTP_HOST empty to run without delivery; invitations
    # still work and the one-time link is shown in the admin console.
    smtp_host: str = os.getenv("SMTP_HOST", "")
    smtp_port: int = int(os.getenv("SMTP_PORT", "587"))
    smtp_username: str = os.getenv("SMTP_USERNAME", "")
    smtp_password: str = os.getenv("SMTP_PASSWORD", "")
    smtp_from_email: str = os.getenv("SMTP_FROM_EMAIL", "")
    smtp_from_name: str = os.getenv("SMTP_FROM_NAME", "Clarity CRM")
    smtp_use_tls: bool = _bool("SMTP_USE_TLS", True)
    smtp_use_ssl: bool = _bool("SMTP_USE_SSL", False)
    smtp_timeout_seconds: int = int(os.getenv("SMTP_TIMEOUT_SECONDS", "15"))

    @property
    def smtp_configured(self) -> bool:
        return bool(self.smtp_host.strip() and self.smtp_from_email.strip())

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() == "production"

    @property
    def cors_origin_list(self) -> list[str]:
        configured = [item.strip() for item in self.cors_origins.split(",") if item.strip()]
        origins = [self.frontend_url, "http://localhost:3000", "http://127.0.0.1:3000", *configured]
        # Preserve order while removing duplicates.
        return list(dict.fromkeys(origin for origin in origins if origin))


@lru_cache
def get_settings() -> Settings:
    return Settings()
