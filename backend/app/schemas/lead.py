from datetime import datetime

from pydantic import BaseModel, Field

from app.models.lead import LeadStatus
from app.schemas.sanitized import SanitizedModel


class LeadCreate(SanitizedModel):
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    email: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=50)
    source: str | None = Field(default=None, max_length=100)
    notes: str | None = None
    company_id: int | None = None
    owner_id: int | None = None


class LeadUpdate(SanitizedModel):
    first_name: str | None = Field(default=None, min_length=1, max_length=100)
    last_name: str | None = Field(default=None, min_length=1, max_length=100)
    email: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=50)
    source: str | None = Field(default=None, max_length=100)
    status: LeadStatus | None = None
    notes: str | None = None
    company_id: int | None = None
    owner_id: int | None = None
    status_reason: str | None = Field(default=None, max_length=500)


class LeadResponse(BaseModel):
    id: int
    first_name: str
    last_name: str
    email: str | None
    phone: str | None
    source: str | None
    status: LeadStatus
    notes: str | None
    company_id: int | None
    owner_id: int | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class DuplicateLead(BaseModel):
    id: int
    first_name: str
    last_name: str
    email: str | None
    phone: str | None
    source: str | None
    status: LeadStatus
    company_id: int | None
    owner_id: int | None
    owner_name: str | None = None
    score: int
    confidence: str
    reasons: list[str] = []
    created_at: datetime
    updated_at: datetime


class DuplicateLeadList(BaseModel):
    items: list[DuplicateLead]
    checked_lead_id: int


class LeadMergeRequest(SanitizedModel):
    duplicate_ids: list[int] = Field(min_length=1, max_length=10)


class LeadMergeResponse(BaseModel):
    target: LeadResponse
    merged_ids: list[int]
    moved_activity_count: int
    archived_count: int
