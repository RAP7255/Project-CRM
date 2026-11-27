from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.activity import Activity
from app.models.lead import Lead, LeadStatus
from app.models.opportunity import Opportunity, OpportunityStage
from app.models.user import User, UserRole
from app.schemas.dashboard import DashboardSummary

router = APIRouter(prefix="/dashboard")


@router.get("/summary", response_model=DashboardSummary)
def get_summary(db: Annotated[Session, Depends(get_db)], current_user: Annotated[User, Depends(get_current_user)]):
    lead_query = db.query(Lead).filter(Lead.is_archived.is_(False))
    opportunity_query = db.query(Opportunity)
    activity_query = db.query(Activity).filter(Activity.is_completed.is_(False))
    if current_user.role not in (UserRole.ADMIN, UserRole.SALES_MANAGER):
        lead_query = lead_query.filter(Lead.owner_id == current_user.id)
        opportunity_query = opportunity_query.filter(Opportunity.owner_id == current_user.id)
        activity_query = activity_query.filter(Activity.owner_id == current_user.id)

    total_leads = lead_query.count()
    new_leads = lead_query.filter(Lead.status == LeadStatus.NEW).count()
    qualified_leads = lead_query.filter(Lead.status == LeadStatus.QUALIFIED).count()
    open_deals = opportunity_query.filter(Opportunity.stage.notin_([OpportunityStage.WON, OpportunityStage.LOST]))
    won_deals_query = opportunity_query.filter(Opportunity.stage == OpportunityStage.WON)
    return DashboardSummary(
        total_leads=total_leads,
        new_leads=new_leads,
        qualified_leads=qualified_leads,
        open_opportunities=open_deals.count(),
        won_deals=won_deals_query.count(),
        lost_deals=opportunity_query.filter(Opportunity.stage == OpportunityStage.LOST).count(),
        pipeline_value=open_deals.with_entities(func.coalesce(func.sum(Opportunity.amount), 0)).scalar() or Decimal("0"),
        won_revenue=won_deals_query.with_entities(func.coalesce(func.sum(Opportunity.amount), 0)).scalar() or Decimal("0"),
        pending_follow_ups=activity_query.count(),
    )
