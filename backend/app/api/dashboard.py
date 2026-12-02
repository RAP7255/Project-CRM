from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.access import apply_owner_scope
from app.core.database import get_db
from app.core.dependencies import business_user, get_current_user
from app.models.activity import Activity
from app.models.lead import Lead, LeadStatus
from app.models.opportunity import Opportunity, OpportunityStage
from app.models.user import User
from app.schemas.dashboard import DashboardSummary, SearchResponse, WorkspaceDashboard
from app.schemas.performance import MyPerformance
from app.services.analytics import build_workspace_dashboard, global_search
from app.services.performance import build_my_performance

router = APIRouter(prefix="/dashboard")


@router.get("/summary", response_model=DashboardSummary)
def get_summary(db: Annotated[Session, Depends(get_db)], current_user: Annotated[User, Depends(business_user)]):
    lead_query = db.query(Lead).filter(Lead.is_archived.is_(False))
    opportunity_query = db.query(Opportunity)
    activity_query = db.query(Activity).filter(Activity.is_completed.is_(False))
    lead_query = apply_owner_scope(lead_query, Lead.owner_id, db, current_user)
    opportunity_query = apply_owner_scope(opportunity_query, Opportunity.owner_id, db, current_user)
    activity_query = apply_owner_scope(activity_query, Activity.owner_id, db, current_user)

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


@router.get("/workspace", response_model=WorkspaceDashboard)
def get_workspace(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    return build_workspace_dashboard(db, current_user)


@router.get("/my-performance", response_model=MyPerformance)
def get_my_performance(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(business_user)],
):
    return build_my_performance(db, current_user)


@router.get("/search", response_model=SearchResponse)
def search(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(business_user)],
    q: str = Query(min_length=2, max_length=80),
    limit: int = Query(5, ge=1, le=20),
):
    return SearchResponse(query=q, hits=global_search(db, current_user, q, limit))
