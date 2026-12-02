from pydantic import BaseModel


class CockpitMetric(BaseModel):
    key: str
    label: str
    value: float | int | str
    format: str = "number"
    hint: str | None = None
    tone: str = "indigo"


class ForecastBucket(BaseModel):
    key: str
    label: str
    value: float
    count: int
    tone: str = "indigo"


class TeamLoadRow(BaseModel):
    user_id: int
    name: str
    role: str
    open_deals: int
    pipeline_value: float
    overdue_followups: int
    leads: int
    win_rate: float
    last_activity_at: str | None = None
    flag: str | None = None


class HygieneItem(BaseModel):
    opportunity_id: int
    name: str
    owner: str | None = None
    amount: float
    risk_level: str
    risk_score: int
    reasons: list[str] = []
    recommended_action: str
    link: str


class CoachingItem(BaseModel):
    agent_id: int
    agent: str
    signal: str
    detail: str
    severity: str = "info"


class WinItem(BaseModel):
    opportunity_id: int
    name: str
    owner: str | None = None
    amount: float
    won_at: str | None = None


class CockpitResponse(BaseModel):
    role: str
    role_label: str
    as_of: str
    metrics: list[CockpitMetric]
    forecast: list[ForecastBucket]
    team_load: list[TeamLoadRow]
    hygiene: list[HygieneItem]
    coaching: list[CoachingItem]
    recent_wins: list[WinItem]
