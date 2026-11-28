from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel


class DashboardSummary(BaseModel):
    total_leads: int
    new_leads: int
    qualified_leads: int
    open_opportunities: int
    won_deals: int
    lost_deals: int
    pipeline_value: Decimal
    won_revenue: Decimal
    pending_follow_ups: int


class DashboardCard(BaseModel):
    key: str
    label: str
    value: float | int | str
    format: str = "number"
    hint: str | None = None
    tone: str = "indigo"


class ChartPoint(BaseModel):
    label: str
    value: float
    secondary: float | None = None


class ChartSeries(BaseModel):
    key: str
    label: str
    kind: str = "bar"
    points: list[ChartPoint]


class FunnelStage(BaseModel):
    key: str
    label: str
    count: int
    value: float = 0


class DashboardTable(BaseModel):
    key: str
    label: str
    columns: list[str]
    rows: list[dict[str, Any]]


class AlertItem(BaseModel):
    key: str
    title: str
    detail: str | None = None
    severity: str = "info"
    link: str | None = None
    occurred_at: datetime | None = None


class WorkspaceDashboard(BaseModel):
    role: str
    role_label: str
    headline: str
    cards: list[DashboardCard]
    charts: list[ChartSeries] = []
    funnel: list[FunnelStage] = []
    tables: list[DashboardTable] = []
    alerts: list[AlertItem] = []


class SearchHit(BaseModel):
    entity_type: str
    entity_id: int
    title: str
    subtitle: str | None = None
    link: str


class SearchResponse(BaseModel):
    query: str
    hits: list[SearchHit]
