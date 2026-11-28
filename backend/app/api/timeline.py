from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.access import apply_activity_visibility, apply_owner_scope
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.activity import Activity, Attachment
from app.models.audit import AuditLog
from app.models.company import Company
from app.models.contact import Contact
from app.models.lead import Lead
from app.models.opportunity import Opportunity
from app.models.user import User
from app.schemas.activity import TimelineEvent, TimelineResponse

router = APIRouter(prefix="/timeline")

ENTITY_LABELS = {
    "lead": "Lead",
    "contact": "Contact",
    "company": "Company",
    "opportunity": "Opportunity",
}


def load_entity(entity_type: str, entity_id: int, db: Session, user: User):
    if entity_type == "lead":
        query = apply_owner_scope(db.query(Lead).filter(Lead.id == entity_id), Lead.owner_id, db, user)
        entity = query.first()
    elif entity_type == "contact":
        query = apply_owner_scope(db.query(Contact).filter(Contact.id == entity_id), Contact.owner_id, db, user)
        entity = query.first()
    elif entity_type == "opportunity":
        query = apply_owner_scope(db.query(Opportunity).filter(Opportunity.id == entity_id), Opportunity.owner_id, db, user)
        entity = query.first()
    elif entity_type == "company":
        entity = db.get(Company, entity_id)
    else:
        raise HTTPException(status_code=422, detail="Unsupported entity type")
    if not entity:
        raise HTTPException(status_code=404, detail="Record not found")
    return entity


def entity_activity_query(entity_type: str, entity_id: int, db: Session):
    if entity_type == "lead":
        return db.query(Activity).filter(Activity.lead_id == entity_id)
    if entity_type == "contact":
        return db.query(Activity).filter(Activity.contact_id == entity_id)
    if entity_type == "opportunity":
        return db.query(Activity).filter(Activity.opportunity_id == entity_id)
    contact_ids = [row[0] for row in db.query(Contact.id).filter(Contact.company_id == entity_id).all()]
    lead_ids = [row[0] for row in db.query(Lead.id).filter(Lead.company_id == entity_id).all()]
    opportunity_ids = [row[0] for row in db.query(Opportunity.id).filter(Opportunity.company_id == entity_id).all()]
    conditions = [Activity.company_id == entity_id]
    if contact_ids:
        conditions.append(Activity.contact_id.in_(contact_ids))
    if lead_ids:
        conditions.append(Activity.lead_id.in_(lead_ids))
    if opportunity_ids:
        conditions.append(Activity.opportunity_id.in_(opportunity_ids))
    return db.query(Activity).filter(or_(*conditions))


def humanize(action: str) -> str:
    return action.replace(".", " ").replace("_", " ").capitalize()


@router.get("/{entity_type}/{entity_id}", response_model=TimelineResponse)
def get_timeline(
    entity_type: str,
    entity_id: int,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    limit: int = Query(200, ge=1, le=500),
):
    entity = load_entity(entity_type, entity_id, db, current_user)
    query = entity_activity_query(entity_type, entity_id, db)
    query = apply_activity_visibility(query, Activity, current_user)
    activities = query.order_by(Activity.created_at.desc()).limit(limit).all()

    activity_ids = [activity.id for activity in activities]
    counts: dict[int, int] = {}
    if activity_ids:
        counts = {
            row[0]: row[1]
            for row in db.query(Attachment.activity_id, func.count(Attachment.id))
            .filter(Attachment.activity_id.in_(activity_ids))
            .group_by(Attachment.activity_id)
            .all()
        }

    owner_ids = {activity.owner_id for activity in activities}
    owner_names = {
        row[0]: row[1]
        for row in db.query(User.id, User.full_name).filter(User.id.in_(owner_ids)).all()
    } if owner_ids else {}

    events: list[TimelineEvent] = []
    for activity in activities:
        events.append(
            TimelineEvent(
                kind="activity",
                type=activity.type.value if hasattr(activity.type, "value") else str(activity.type),
                title=activity.subject,
                description=activity.description,
                occurred_at=activity.interaction_at or activity.created_at,
                visibility=activity.visibility,
                owner_id=activity.owner_id,
                owner_name=owner_names.get(activity.owner_id),
                activity_id=activity.id,
                attachment_count=counts.get(activity.id, 0),
                metadata={
                    "outcome": activity.outcome,
                    "pain_points": activity.pain_points,
                    "objections": activity.objections,
                    "budget_signal": activity.budget_signal,
                    "decision_maker": activity.decision_maker,
                    "next_action": activity.next_action,
                    "follow_up_at": activity.follow_up_at.isoformat() if activity.follow_up_at else None,
                    "due_at": activity.due_at.isoformat() if activity.due_at else None,
                    "is_completed": activity.is_completed,
                },
            )
        )

    audit_entries = (
        db.query(AuditLog)
        .filter(AuditLog.entity_type == entity_type, AuditLog.entity_id == entity_id)
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
        .all()
    )
    for entry in audit_entries:
        events.append(
            TimelineEvent(
                kind="audit",
                type=entry.action,
                title=humanize(entry.action),
                description=None,
                occurred_at=entry.created_at,
                owner_id=entry.actor_id,
                owner_name=entry.actor_name,
                metadata=entry.details or {},
            )
        )

    created_at = getattr(entity, "created_at", None)
    if created_at:
        events.append(
            TimelineEvent(
                kind="record",
                type="created",
                title=f"{ENTITY_LABELS[entity_type]} created",
                occurred_at=created_at,
                owner_id=getattr(entity, "owner_id", None),
                metadata={"status": str(getattr(entity, "status", getattr(entity, "stage", "")))},
            )
        )

    events.sort(key=lambda event: event.occurred_at, reverse=True)
    return TimelineResponse(entity_type=entity_type, entity_id=entity_id, events=events[:limit])
