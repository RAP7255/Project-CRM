from datetime import date, datetime

from pydantic import BaseModel, Field, field_validator

from app.core.passwords import validate_new_password
from app.models.user import UserRole
from app.schemas.sanitized import SanitizedModel


class RegisterRequest(SanitizedModel):
    email: str = Field(min_length=5, max_length=255)
    full_name: str = Field(min_length=2, max_length=255)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("password")
    @classmethod
    def strong_password(cls, value: str) -> str:
        return validate_new_password(value)


class LoginRequest(SanitizedModel):
    # Accepts a work email or an exact full name.
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=128)


class UserResponse(BaseModel):
    id: int
    email: str
    full_name: str
    role: str
    role_label: str | None = None
    is_active: bool
    team_id: int | None = None
    manager_id: int | None = None
    territory_id: int | None = None
    job_title: str | None = None
    phone: str | None = None
    employee_id: str | None = None
    hire_date: date | None = None
    last_login_at: datetime | None = None
    onboarding_completed_at: datetime | None = None

    model_config = {"from_attributes": True}


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int = 3600
    refresh_expires_in: int = 2592000
    user: UserResponse


class RefreshRequest(SanitizedModel):
    refresh_token: str = Field(min_length=20, max_length=256)


class PasswordResetConfirm(SanitizedModel):
    token: str = Field(min_length=20)
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def strong_password(cls, value: str) -> str:
        return validate_new_password(value)


class PasswordResetRequest(SanitizedModel):
    email: str = Field(min_length=5, max_length=255)


class PasswordResetRequestedResponse(BaseModel):
    detail: str
    expires_in_minutes: int


class PasswordResetValidate(SanitizedModel):
    token: str = Field(min_length=20)


class PasswordResetValidateResponse(BaseModel):
    email: str
    expires_at: datetime


class PasswordChangeRequest(SanitizedModel):
    current_password: str = Field(min_length=8, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def strong_password(cls, value: str) -> str:
        return validate_new_password(value)


class ProfileUpdate(SanitizedModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=255)
    phone: str | None = Field(default=None, max_length=50)
    job_title: str | None = Field(default=None, max_length=120)


def is_valid_role(role: str) -> bool:
    return role in UserRole.ALL
