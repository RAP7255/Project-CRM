from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field

from app.models.lead import LeadStatus
from app.models.opportunity import OpportunityStage
from app.schemas.opportunity import OpportunityResponse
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
    owner_name: str | None = None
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


class LeadConvertRequest(SanitizedModel):
    name: str | None = Field(default=None, max_length=255)
    amount: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    stage: OpportunityStage = OpportunityStage.QUALIFICATION
    probability: int = Field(default=20, ge=0, le=100)
    expected_close_date: datetime | None = None
    solution_type: str | None = Field(default=None, max_length=40)
    oem_vendor: str | None = Field(default=None, max_length=120)
    sku_reference: str | None = Field(default=None, max_length=120)
    license_seats: int | None = Field(default=None, ge=1, le=10_000_000)
    contract_term_months: int | None = Field(default=None, ge=1, le=120)
    renewal_date: datetime | None = None
    tender_due_date: datetime | None = None
    quote_reference: str | None = Field(default=None, max_length=120)
    gross_margin_percent: Decimal | None = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)
    owner_id: int | None = None


class LeadConvertResponse(BaseModel):
    lead: LeadResponse
    opportunity: OpportunityResponse
