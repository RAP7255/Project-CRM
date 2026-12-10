from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.models.mail_account import UserMailAccount

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class MailAccountUpsert(BaseModel):
    email_address: str = Field(min_length=5, max_length=255, pattern=EMAIL_PATTERN)
    display_name: str | None = Field(default=None, max_length=120)
    smtp_host: str = Field(min_length=1, max_length=255)
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str | None = Field(default=None, max_length=255)
    smtp_password: str | None = Field(default=None, max_length=512)
    use_tls: bool = True
    use_ssl: bool = False

    @field_validator("email_address", "smtp_host", "smtp_username", "display_name", mode="before")
    @classmethod
    def trim(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("smtp_username", "display_name", mode="after")
    @classmethod
    def blank_to_none(cls, value):
        return value or None

    @field_validator("use_ssl")
    @classmethod
    def not_both_tls_and_ssl(cls, value, info):
        if value and info.data.get("use_tls"):
            raise ValueError("Choose either STARTTLS or SSL, not both")
        return value


class MailAccountResponse(BaseModel):
    id: int
    email_address: str
    display_name: str | None
    smtp_host: str
    smtp_port: int
    smtp_username: str | None
    has_password: bool
    use_tls: bool
    use_ssl: bool
    is_verified: bool
    last_verified_at: datetime | None
    updated_at: datetime

    @classmethod
    def from_model(cls, account: UserMailAccount) -> "MailAccountResponse":
        return cls(
            id=account.id,
            email_address=account.email_address,
            display_name=account.display_name,
            smtp_host=account.smtp_host,
            smtp_port=account.smtp_port,
            smtp_username=account.smtp_username,
            has_password=bool(account.smtp_password_encrypted),
            use_tls=account.use_tls,
            use_ssl=account.use_ssl,
            is_verified=account.is_verified,
            last_verified_at=account.last_verified_at,
            updated_at=account.updated_at,
        )


class MailResultResponse(BaseModel):
    delivered: bool
    detail: str


class InviteValidateRequest(BaseModel):
    token: str = Field(min_length=20, max_length=512)


class InviteValidateResponse(BaseModel):
    email: str
    full_name: str
    role: str
    role_label: str
    expires_at: datetime
