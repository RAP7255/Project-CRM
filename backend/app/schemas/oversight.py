from datetime import datetime

from pydantic import BaseModel


class OversightCapability(BaseModel):
    key: str
    label: str
    detail: str


class AuthorizationRoleSummary(BaseModel):
    role: str
    label: str
    active_users: int
    read_scope: str
    write_scope: str
    can_manage_team: bool
    private_notes: str


class AuthorizationUserRow(BaseModel):
    id: int
    full_name: str
    email: str
    role: str
    role_label: str
    team: str | None
    manager: str | None
    is_active: bool
    visible_owners: int
    can_write_customers: bool
    can_manage_team_data: bool
    can_read_all: bool
    private_notes: str
    last_login_at: datetime | None


class AuthorizationOverview(BaseModel):
    roles: list[AuthorizationRoleSummary]
    users: list[AuthorizationUserRow]
    capabilities: list[OversightCapability]


class FilterOption(BaseModel):
    id: int
    name: str
    detail: str | None = None


class OversightFilters(BaseModel):
    teams: list[FilterOption]
    managers: list[FilterOption]
    agents: list[FilterOption]
    people: list[FilterOption]


class PerformanceScope(BaseModel):
    team_id: int | None = None
    manager_id: int | None = None
    agent_id: int | None = None
    team_name: str | None = None
    manager_name: str | None = None
    individual_name: str | None = None
    owner_count: int = 0


class PerformanceTotals(BaseModel):
    people: int
    teams: int
    managers: int
    agents: int
    leads: int
    open_deals: int
    pipeline_value: float
    weighted_forecast: float
    won_deals: int
    lost_deals: int
    won_revenue: float
    win_rate: float
    activities_completed: int
    overdue_follow_ups: int
    stalled_deals: int
    renewals_due_90d: int
    tenders_due_30d: int


class TeamPerformanceRow(BaseModel):
    team_id: int | None
    team: str
    manager: str | None
    members: int
    leads: int
    open_deals: int
    pipeline_value: float
    won_deals: int
    lost_deals: int
    won_revenue: float
    win_rate: float
    activities_completed: int
    overdue_follow_ups: int


class ManagerPerformanceRow(BaseModel):
    user_id: int
    name: str
    team: str | None
    members: int
    leads: int
    open_deals: int
    pipeline_value: float
    won_deals: int
    lost_deals: int
    won_revenue: float
    win_rate: float
    overdue_follow_ups: int


class IndividualPerformanceRow(BaseModel):
    user_id: int
    name: str
    role: str
    role_label: str
    team: str | None
    manager: str | None
    is_active: bool
    leads: int
    open_deals: int
    pipeline_value: float
    won_deals: int
    lost_deals: int
    won_revenue: float
    win_rate: float
    activities_completed: int
    overdue_follow_ups: int
    last_activity_at: datetime | None


class CentralizedPerformance(BaseModel):
    as_of: datetime
    scope: PerformanceScope
    totals: PerformanceTotals
    by_team: list[TeamPerformanceRow]
    by_manager: list[ManagerPerformanceRow]
    by_individual: list[IndividualPerformanceRow]
