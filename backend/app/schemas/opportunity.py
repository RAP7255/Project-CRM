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
    company_id: int | None = None
    contact_id: int | None = None
    owner_id: int | None = None


class OpportunityResponse(BaseModel):
    id: int
    name: str
    amount: Decimal | None
    stage: OpportunityStage
    probability: int
    expected_close_date: datetime | None
    source: str | None
    lost_reason: str | None
    company_id: int | None
    contact_id: int | None
    owner_id: int | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
