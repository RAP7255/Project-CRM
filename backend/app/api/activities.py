from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_roles
from app.models.activity import Activity
from app.models.contact import Contact
from app.models.lead import Lead
from app.models.opportunity import Opportunity
from app.models.user import User, UserRole
from app.schemas.activity import ActivityCreate, ActivityResponse, ActivityUpdate

router = APIRouter(prefix="/activities")
write_access = Depends(require_roles(UserRole.ADMIN, UserRole.SALES_MANAGER, UserRole.SALES_REPRESENTATIVE))


def validate_links(payload: ActivityCreate, db: Session) -> None:
    if payload.lead_id and not db.get(Lead, payload.lead_id): raise HTTPException(status_code=404, detail="Lead not found")
    if payload.contact_id and not db.get(Contact, payload.contact_id): raise HTTPException(status_code=404, detail="Contact not found")
    if payload.opportunity_id and not db.get(Opportunity, payload.opportunity_id): raise HTTPException(status_code=404, detail="Opportunity not found")


def get_activity(activity_id: int, db: Session, user: User) -> Activity:
    query = db.query(Activity).filter(Activity.id == activity_id)
    if user.role not in (UserRole.ADMIN, UserRole.SALES_MANAGER): query = query.filter(Activity.owner_id == user.id)
    activity = query.first()
    if not activity: raise HTTPException(status_code=404, detail="Activity not found")
    return activity


@router.get("", response_model=list[ActivityResponse])
def list_activities(db: Annotated[Session, Depends(get_db)], current_user: Annotated[User, Depends(get_current_user)], lead_id: int | None = None, contact_id: int | None = None, opportunity_id: int | None = None, limit: int = Query(50, ge=1, le=100)):
    query = db.query(Activity)
    if current_user.role not in (UserRole.ADMIN, UserRole.SALES_MANAGER): query = query.filter(Activity.owner_id == current_user.id)
    if lead_id: query = query.filter(Activity.lead_id == lead_id)
    if contact_id: query = query.filter(Activity.contact_id == contact_id)
    if opportunity_id: query = query.filter(Activity.opportunity_id == opportunity_id)
    return query.order_by(Activity.created_at.desc()).limit(limit).all()


@router.post("", response_model=ActivityResponse, status_code=status.HTTP_201_CREATED)
def create_activity(payload: ActivityCreate, db: Annotated[Session, Depends(get_db)], current_user: Annotated[User, write_access]):
    validate_links(payload, db)
    activity = Activity(**payload.model_dump(), owner_id=current_user.id)
    db.add(activity); db.commit(); db.refresh(activity)
    return activity


@router.patch("/{activity_id}", response_model=ActivityResponse)
def update_activity(activity_id: int, payload: ActivityUpdate, db: Annotated[Session, Depends(get_db)], current_user: Annotated[User, write_access]):
    activity = get_activity(activity_id, db, current_user)
    values = payload.model_dump(exclude_unset=True)
    for field, value in values.items(): setattr(activity, field, value)
    if values.get("is_completed") is True and not activity.completed_at: activity.completed_at = datetime.utcnow()
    if values.get("is_completed") is False: activity.completed_at = None
    db.commit(); db.refresh(activity)
    return activity
