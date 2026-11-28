from datetime import datetime
from typing import Any

from pydantic import BaseModel


class ReportListItem(BaseModel):
    id: int
    period: str
    period_start: datetime
    period_end: datetime
    title: str
    created_by_id: int
    created_by_name: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class ReportResponse(ReportListItem):
    payload: dict[str, Any]


class ReportGenerateResult(BaseModel):
    report: ReportResponse


class ReportMetric(BaseModel):
    key: str
    label: str
    value: float | int | str
    format: str = "number"
    hint: str | None = None


class LeaderboardRow(BaseModel):
    user_id: int
    name: str
    leads_created: int
    activities_completed: int
    won_deals: int
    lost_deals: int
    won_revenue: float
    win_rate: float


class SourceRow(BaseModel):
    source: str
    leads: int
    won_deals: int
    won_revenue: float


class LostReasonRow(BaseModel):
    reason: str
    deals: int
    value: float


class RiskRow(BaseModel):
    kind: str
    title: str
    detail: str | None = None
    owner: str | None = None
    link: str | None = None
