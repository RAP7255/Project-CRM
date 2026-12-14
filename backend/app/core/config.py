import os
from dataclasses import dataclass
from functools import lru_cache

from dotenv import load_dotenv

load_dotenv()

# Exactly one well-known placeholder is rejected outright; anything else is
# accepted so a running deployment is never taken down by a length check.
DEFAULT_SECRET_KEY = "development-secret-key-change-before-production-2026"


def assert_production_secret(environment: str, secret_key: str) -> None:
    """Refuse to run production with an empty or default signing key.

    A known secret key lets anyone mint valid access tokens for any account.
    """
    if environment.strip().lower() != "production":
        return
    if not (secret_key or "").strip() or (secret_key or "").strip() == DEFAULT_SECRET_KEY:
        raise RuntimeError(
            "SECRET_KEY must be set to a unique, random value before running in production"
        )


def _bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, "true" if default else "false").strip().lower() in {"1", "true", "yes", "on"}


def normalize_route_path(value: str | None, fallback: str) -> str:
    """Normalise a configurable URL path such as /docs or /internal/api-docs."""
    cleaned = (value or "").strip()
    if not cleaned:
        return fallback
    if not cleaned.startswith("/"):
        cleaned = f"/{cleaned}"
    cleaned = cleaned.rstrip("/")
    return cleaned or fallback


def docs_enabled_for(
    environment: str,
    raw: str | None,
    username: str = "",
    password: str = "",
) -> bool:
    """API docs are only served when credentials are configured.

    Production defaults to off; set DOCS_ENABLED=true to enable them there.
    Without DOCS_USERNAME and DOCS_PASSWORD the docs stay disabled everywhere.
    """
    if not username.strip() or not password:
        return False
    if raw is not None:
        return raw.strip().lower() in {"1", "true", "yes", "on"}
    return environment.strip().lower() != "production"


@dataclass(frozen=True)
class Settings:
    app_name: str = os.getenv("APP_NAME", "AI CRM API")
    environment: str = os.getenv("ENVIRONMENT", "development")
    api_prefix: str = "/api/v1"
    frontend_url: str = os.getenv("FRONTEND_URL", "http://localhost:3000")
    cors_origins: str = os.getenv("CORS_ORIGINS", "")
    secret_key: str = os.getenv("SECRET_KEY", DEFAULT_SECRET_KEY)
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
    docs_path: str = normalize_route_path(os.getenv("DOCS_PATH"), "/docs")
    redoc_path: str = normalize_route_path(os.getenv("REDOC_PATH"), "/redoc")
    openapi_path: str = normalize_route_path(os.getenv("OPENAPI_PATH"), "/openapi.json")
    docs_login_path: str = normalize_route_path(os.getenv("DOCS_LOGIN_PATH"), "/docs-login")
    docs_logout_path: str = normalize_route_path(os.getenv("DOCS_LOGOUT_PATH"), "/docs-logout")
    docs_session_minutes: int = int(os.getenv("DOCS_SESSION_MINUTES", "480"))
    docs_login_rate_limit: int = int(os.getenv("DOCS_LOGIN_RATE_LIMIT", "5"))
    docs_login_window_seconds: int = int(os.getenv("DOCS_LOGIN_WINDOW_SECONDS", "300"))
    docs_username: str = os.getenv("DOCS_USERNAME", "")
    docs_password: str = os.getenv("DOCS_PASSWORD", "")
    docs_enabled: bool = docs_enabled_for(
        os.getenv("ENVIRONMENT", "development"),
        os.getenv("DOCS_ENABLED"),
        os.getenv("DOCS_USERNAME", ""),
        os.getenv("DOCS_PASSWORD", ""),
    )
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
    # Outgoing email. "auto" prefers the HTTPS API (Render Free and most
    # serverless hosts block outbound SMTP), then falls back to SMTP.
    email_provider: str = os.getenv("EMAIL_PROVIDER", "auto")
    # Resend (https://resend.com) is the supported HTTPS provider.
    resend_api_key: str = os.getenv("RESEND_API_KEY", "")
    email_from_email: str = os.getenv("EMAIL_FROM", "")
    email_from_name: str = os.getenv("EMAIL_FROM_NAME", "")
    email_api_url: str = os.getenv("EMAIL_API_URL", "https://api.resend.com/emails")
    email_api_timeout_seconds: int = int(os.getenv("EMAIL_API_TIMEOUT_SECONDS", "15"))
    # SMTP remains available as a fallback for hosts that allow it.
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
    def workspace_from_email(self) -> str:
        # EMAIL_FROM is shared by every provider; fall back to SMTP_FROM_EMAIL so
        # an existing SMTP-only deployment keeps working unchanged.
        return (self.email_from_email or self.smtp_from_email).strip()

    @property
    def workspace_from_name(self) -> str:
        name = (self.email_from_name or self.smtp_from_name or "Clarity CRM").strip()
        return name or "Clarity CRM"

    @property
    def smtp_configured(self) -> bool:
        return bool(self.smtp_host.strip() and self.smtp_from_email.strip())

    @property
    def http_email_configured(self) -> bool:
        return bool(self.resend_api_key.strip() and self.workspace_from_email)

    @property
    def email_provider_name(self) -> str | None:
        """Return the provider that can actually deliver mail, if any."""

        provider = (self.email_provider or "auto").strip().lower()
        if provider in {"none", "off", "disabled"}:
            return None
        if provider in {"resend", "http", "https"}:
            return "resend" if self.http_email_configured else None
        if provider == "smtp":
            return "smtp" if self.smtp_configured else None
        # auto: HTTPS first because Render Free blocks SMTP ports.
        if self.http_email_configured:
            return "resend"
        if self.smtp_configured:
            return "smtp"
        return None

    @property
    def workspace_email_configured(self) -> bool:
        return self.email_provider_name is not None

    @property
    def workspace_email_preferred(self) -> bool:
        """True when workspace mail (configured or explicitly selected) should be used.

        System mail must never silently switch to a recipient's personal mailbox
        when the workspace provider is selected but misconfigured.
        """

        provider = (self.email_provider or "auto").strip().lower()
        if provider in {"none", "off", "disabled"}:
            return False
        if provider in {"resend", "http", "https", "smtp"}:
            return True
        return self.http_email_configured or self.smtp_configured

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() == "production"

    @property
    def cors_origin_list(self) -> list[str]:
        configured = [item.strip() for item in self.cors_origins.split(",") if item.strip()]
        # Local development origins are never allowed in production.
        local = [] if self.is_production else ["http://localhost:3000", "http://127.0.0.1:3000"]
        origins = [self.frontend_url, *local, *configured]
        # Preserve order while removing duplicates.
        return list(dict.fromkeys(origin for origin in origins if origin))


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    assert_production_secret(settings.environment, settings.secret_key)
    return settings
