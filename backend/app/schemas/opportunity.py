from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field

from app.models.opportunity import OpportunityStage
from app.schemas.sanitized import SanitizedModel


class OpportunityCreate(SanitizedModel):
    name: str = Field(min_length=1, max_length=255)
    amount: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    stage: OpportunityStage = OpportunityStage.QUALIFICATION
    probability: int = Field(default=0, ge=0, le=100)
    expected_close_date: datetime | None = None
    source: str | None = Field(default=None, max_length=100)
    lost_reason: str | None = Field(default=None, max_length=255)
    solution_type: str | None = Field(default=None, max_length=40)
    oem_vendor: str | None = Field(default=None, max_length=120)
    sku_reference: str | None = Field(default=None, max_length=120)
    license_seats: int | None = Field(default=None, ge=1, le=10_000_000)
    contract_term_months: int | None = Field(default=None, ge=1, le=120)
    renewal_date: datetime | None = None
    tender_due_date: datetime | None = None
    quote_reference: str | None = Field(default=None, max_length=120)
    gross_margin_percent: Decimal | None = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)
    company_id: int | None = None
    contact_id: int | None = None
    owner_id: int | None = None


class OpportunityUpdate(SanitizedModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    amount: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    stage: OpportunityStage | None = None
    probability: int | None = Field(default=None, ge=0, le=100)
    expected_close_date: datetime | None = None
    source: str | None = Field(default=None, max_length=100)
    lost_reason: str | None = Field(default=None, max_length=255)
    solution_type: str | None = Field(default=None, max_length=40)
    oem_vendor: str | None = Field(default=None, max_length=120)
    sku_reference: str | None = Field(default=None, max_length=120)
    license_seats: int | None = Field(default=None, ge=1, le=10_000_000)
    contract_term_months: int | None = Field(default=None, ge=1, le=120)
    renewal_date: datetime | None = None
    tender_due_date: datetime | None = None
    quote_reference: str | None = Field(default=None, max_length=120)
    gross_margin_percent: Decimal | None = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)
    company_id: int | None = None
    contact_id: int | None = None
    owner_id: int | None = None


class PipelineCalendarItem(BaseModel):
    kind: str
    opportunity_id: int
    name: str
    date: datetime
    days_until: int
    status: str
    amount: float
    owner: str
    stage: str
    solution_type: str | None
    solution_label: str
    oem_vendor: str | None
    link: str


class OpportunityResponse(BaseModel):
    id: int
    name: str
    amount: Decimal | None
    stage: OpportunityStage
    probability: int
    expected_close_date: datetime | None
    source: str | None
    lost_reason: str | None
    solution_type: str | None
    oem_vendor: str | None
    sku_reference: str | None
    license_seats: int | None
    contract_term_months: int | None
    renewal_date: datetime | None
    tender_due_date: datetime | None
    quote_reference: str | None
    gross_margin_percent: Decimal | None
    company_id: int | None
    contact_id: int | None
    owner_id: int | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
