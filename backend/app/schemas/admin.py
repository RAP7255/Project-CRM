import re
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.core.passwords import validate_new_password
from app.models.user import UserRole
from app.schemas.mail import EMAIL_PATTERN
from app.schemas.sanitized import SanitizedModel


class TeamCreate(SanitizedModel):
    name: str = Field(min_length=2, max_length=120)
    department: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    manager_id: int | None = None


class TeamUpdate(SanitizedModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    department: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    manager_id: int | None = None
    is_active: bool | None = None


class TeamResponse(BaseModel):
    id: int
    name: str
    department: str | None
    description: str | None
    manager_id: int | None
    is_active: bool
    member_count: int = 0
    created_at: datetime

    model_config = {"from_attributes": True}


class TerritoryCreate(SanitizedModel):
    name: str = Field(min_length=2, max_length=120)
    region: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=1000)


class TerritoryUpdate(SanitizedModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    region: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    is_active: bool | None = None


class TerritoryResponse(BaseModel):
    id: int
    name: str
    region: str | None
    description: str | None
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class AdminUserCreate(SanitizedModel):
    email: str = Field(min_length=5, max_length=255)
    full_name: str = Field(min_length=2, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    role: str = UserRole.SALES_REPRESENTATIVE

    @field_validator("password")
    @classmethod
    def strong_password(cls, value: str) -> str:
        return validate_new_password(value)
    team_id: int | None = None
    manager_id: int | None = None
    territory_id: int | None = None
    job_title: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=50)
    employee_id: str | None = Field(
        default=None,
        max_length=50,
        pattern=r"^(SUP|DIR|MGR|AGT)-\d{4}-\d{5}$",
        description="Unique employee ID, e.g. AGT-2026-00001. Auto-generated when omitted.",
    )
    hire_date: date | None = None


class AdminUserUpdate(SanitizedModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=255)
    role: str | None = None
    team_id: int | None = None
    manager_id: int | None = None
    territory_id: int | None = None
    job_title: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=50)
    employee_id: str | None = Field(default=None, max_length=50)
    hire_date: date | None = None
    is_active: bool | None = None


class AdminUserResponse(BaseModel):
    id: int
    email: str
    full_name: str
    role: str
    role_label: str | None = None
    is_active: bool
    team_id: int | None
    manager_id: int | None
    territory_id: int | None
    job_title: str | None
    phone: str | None
    employee_id: str | None
    hire_date: date | None
    last_login_at: datetime | None
    failed_login_attempts: int = 0
    locked_until: datetime | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class PasswordResetRequest(SanitizedModel):
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def strong_password(cls, value: str) -> str:
        return validate_new_password(value)


class InviteCreate(SanitizedModel):
    email: str = Field(min_length=5, max_length=255)
    full_name: str = Field(min_length=2, max_length=255)
    role: str = UserRole.SALES_REPRESENTATIVE
    team_id: int | None = None
    manager_id: int | None = None
    territory_id: int | None = None


class InviteResponse(BaseModel):
    id: int
    email: str
    full_name: str
    role: str
    team_id: int | None
    manager_id: int | None
    territory_id: int | None
    expires_at: datetime
    accepted_at: datetime | None
    revoked_at: datetime | None
    email_sent_at: datetime | None = None
    email_last_error: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class InviteCreatedResponse(InviteResponse):
    token: str
    invite_url: str
    email_sent: bool = False
    email_detail: str | None = None


class InviteAcceptRequest(SanitizedModel):
    token: str = Field(min_length=20)
    password: str = Field(min_length=8, max_length=128)
    full_name: str | None = Field(default=None, min_length=2, max_length=255)

    @field_validator("password")
    @classmethod
    def strong_password(cls, value: str) -> str:
        return validate_new_password(value)


class UserSessionResponse(BaseModel):
    id: int
    user_id: int
    user_agent: str | None
    ip_address: str | None
    created_at: datetime
    last_used_at: datetime
    expires_at: datetime
    revoked_at: datetime | None

    model_config = {"from_attributes": True}


class AuditLogResponse(BaseModel):
    id: int
    actor_id: int | None
    actor_name: str | None = None
    actor_employee_id: str | None = None
    action: str
    entity_type: str
    entity_id: int | None
    details: dict | None
    changes: dict | None = None
    request_id: str | None = None
    ip_address: str | None
    success: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class AssignmentRequest(BaseModel):
    entity_type: Literal["lead", "contact", "opportunity", "activity"]
    entity_id: int
    owner_id: int


class SecuritySummary(BaseModel):
    active_users: int
    deactivated_users: int
    pending_invites: int
    active_sessions: int
    failed_logins_7d: int
    successful_logins_7d: int
    failed_logins_24h: int = 0
    locked_accounts: int = 0
    stale_accounts: int = 0
    sessions_expiring_24h: int = 0
    recent_events: list[AuditLogResponse]


class AdminSessionResponse(UserSessionResponse):
    user_name: str
    user_email: str
    employee_id: str | None = None
    role: str


class SystemHealth(BaseModel):
    status: str
    app_name: str
    version: str
    environment: str
    server_time: datetime
    uptime_seconds: int
    database_connected: bool
    database_latency_ms: float
    database_dialect: str
    counts: dict[str, int]
    security: dict[str, int]
    configuration: dict[str, str | bool]


class OrganizationSummary(BaseModel):
    users: int
    teams: int
    territories: int
    managers: int
    unassigned_users: int


class EmailTemplateVariableResponse(BaseModel):
    name: str
    description: str
    sample: str


class EmailTemplateResponse(BaseModel):
    key: str
    name: str
    description: str
    subject: str
    html_body: str
    is_customized: bool
    variables: list[EmailTemplateVariableResponse]
    updated_at: datetime | None = None
    updated_by_name: str | None = None


class EmailTemplateUpdate(BaseModel):
    subject: str = Field(min_length=1, max_length=255)
    html_body: str = Field(min_length=1, max_length=60_000)

    @field_validator("subject")
    @classmethod
    def clean_subject(cls, value: str) -> str:
        cleaned = " ".join(value.replace("\x00", "").split())
        if not cleaned:
            raise ValueError("Subject cannot be empty")
        if len(cleaned) > 255:
            raise ValueError("Subject cannot be longer than 255 characters")
        return cleaned

    @field_validator("html_body")
    @classmethod
    def clean_html_body(cls, value: str) -> str:
        cleaned = value.replace("\x00", "").strip()
        if not cleaned:
            raise ValueError("HTML body cannot be empty")
        return cleaned


class EmailTemplatePreviewRequest(BaseModel):
    subject: str | None = Field(default=None, max_length=255)
    html_body: str | None = Field(default=None, max_length=60_000)


class EmailTemplatePreviewResponse(BaseModel):
    subject: str
    html_body: str
    text_body: str


class EmailTemplateTestRequest(EmailTemplatePreviewRequest):
    to: str | None = Field(default=None, max_length=255)

    @field_validator("to")
    @classmethod
    def clean_to(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().lower()
        if not cleaned:
            return None
        if len(cleaned) > 255 or not re.fullmatch(EMAIL_PATTERN, cleaned):
            raise ValueError("Enter a valid email address")
        return cleaned


class EmailTemplateTestResponse(BaseModel):
    delivered: bool
    detail: str
    to: str
