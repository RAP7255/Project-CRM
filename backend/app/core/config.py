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
    allow_public_registration: bool = os.getenv("ALLOW_PUBLIC_REGISTRATION", "false").lower() == "true"


@lru_cache
def get_settings() -> Settings:
    return Settings()
