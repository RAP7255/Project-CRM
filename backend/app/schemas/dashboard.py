from decimal import Decimal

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
