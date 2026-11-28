from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.core.access import WRITE_ROLES, apply_owner_scope, resolve_owner
from app.core.audit import client_ip, record_audit
from app.core.database import get_db
from app.core.dependencies import get_current_user, require_roles
from app.models.activity import Activity
from app.models.contact import Contact
from app.models.lead import Lead
from app.models.opportunity import Opportunity
from app.models.user import User
from app.schemas.activity import ActivityCreate, ActivityResponse, ActivityUpdate

router = APIRouter(prefix="/activities")


def resolve_owner_or_error(db: Session, user: User, owner_id: int | None) -> int:
    try:
        return resolve_owner(db, user, owner_id)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error


def validate_links(payload: ActivityCreate, db: Session) -> None:
    if payload.lead_id and not db.get(Lead, payload.lead_id):
        raise HTTPException(status_code=404, detail="Lead not found")
    if payload.contact_id and not db.get(Contact, payload.contact_id):
        raise HTTPException(status_code=404, detail="Contact not found")
    if payload.opportunity_id and not db.get(Opportunity, payload.opportunity_id):
        raise HTTPException(status_code=404, detail="Opportunity not found")


def get_activity(activity_id: int, db: Session, user: User) -> Activity:
    query = db.query(Activity).filter(Activity.id == activity_id)
    query = apply_owner_scope(query, Activity.owner_id, db, user)
    activity = query.first()
    if not activity:
        raise HTTPException(status_code=404, detail="Activity not found")
    return activity


@router.get("", response_model=list[ActivityResponse])
def list_activities(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    lead_id: int | None = None,
    contact_id: int | None = None,
    opportunity_id: int | None = None,
    limit: int = Query(50, ge=1, le=100),
):
    query = db.query(Activity)
    query = apply_owner_scope(query, Activity.owner_id, db, current_user)
    if lead_id:
        query = query.filter(Activity.lead_id == lead_id)
    if contact_id:
        query = query.filter(Activity.contact_id == contact_id)
    if opportunity_id:
        query = query.filter(Activity.opportunity_id == opportunity_id)
    return query.order_by(Activity.created_at.desc()).limit(limit).all()


@router.post("", response_model=ActivityResponse, status_code=status.HTTP_201_CREATED)
def create_activity(
    payload: ActivityCreate,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles(*WRITE_ROLES))],
    request: Request,
):
    validate_links(payload, db)
    values = payload.model_dump()
    owner_id = resolve_owner_or_error(db, current_user, values.pop("owner_id", None))
    activity = Activity(**values, owner_id=owner_id)
    db.add(activity)
    db.flush()
    if owner_id != current_user.id:
        record_audit(db, action="record.assigned", entity_type="activity", entity_id=activity.id, actor=current_user, details={"owner_id": owner_id}, ip_address=client_ip(request))
    db.commit()
    db.refresh(activity)
    return activity


@router.patch("/{activity_id}", response_model=ActivityResponse)
def update_activity(
    activity_id: int,
    payload: ActivityUpdate,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles(*WRITE_ROLES))],
    request: Request,
):
    activity = get_activity(activity_id, db, current_user)
    values = payload.model_dump(exclude_unset=True)
    if "owner_id" in values:
        new_owner = resolve_owner_or_error(db, current_user, values.pop("owner_id"))
        if new_owner != activity.owner_id:
            record_audit(db, action="record.reassigned", entity_type="activity", entity_id=activity.id, actor=current_user, details={"from": activity.owner_id, "to": new_owner}, ip_address=client_ip(request))
            activity.owner_id = new_owner
    for field, value in values.items():
        setattr(activity, field, value)
    if values.get("is_completed") is True and not activity.completed_at:
        activity.completed_at = datetime.utcnow()
    if values.get("is_completed") is False:
        activity.completed_at = None
    db.commit()
    db.refresh(activity)
    return activity
