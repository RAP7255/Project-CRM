from datetime import datetime

from pydantic import BaseModel

from app.schemas.dashboard import AlertItem, ChartSeries, DashboardCard, FunnelStage


class PerformanceWin(BaseModel):
    id: int
    name: str
    amount: float
    won_at: datetime | None = None


class MyPerformance(BaseModel):
    as_of: datetime
    month_label: str
    metrics: list[DashboardCard]
    revenue_trend: ChartSeries
    activity_mix: list[FunnelStage]
    pipeline: list[FunnelStage]
    streak_days: int
    momentum: int
    momentum_label: str
    focus: list[AlertItem]
    recent_wins: list[PerformanceWin]
