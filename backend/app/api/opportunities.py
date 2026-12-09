from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.core.access import WRITE_ROLES, apply_owner_scope, resolve_owner
from app.core.audit import client_ip, record_audit
from app.core.database import get_db
from app.core.dependencies import get_current_user, require_roles
from app.models.company import Company
from app.models.contact import Contact
from app.models.opportunity import Opportunity, OpportunityStage
from app.models.user import User
from app.schemas.opportunity import (
    OpportunityCreate,
    OpportunityResponse,
    OpportunityUpdate,
    PipelineCalendarItem,
)
from app.services.it_pipeline import upcoming_renewals_and_tenders
from app.services.notifications import manager_ids, notify

router = APIRouter(prefix="/opportunities")


def ensure_relationships(company_id: int | None, contact_id: int | None, db: Session) -> None:
    if company_id and not db.get(Company, company_id):
        raise HTTPException(status_code=404, detail="Company not found")
    if contact_id and not db.get(Contact, contact_id):
        raise HTTPException(status_code=404, detail="Contact not found")


def resolve_owner_or_error(db: Session, user: User, owner_id: int | None) -> int:
    try:
        return resolve_owner(db, user, owner_id)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error


def get_opportunity(opportunity_id: int, db: Session, user: User) -> Opportunity:
    query = db.query(Opportunity).filter(Opportunity.id == opportunity_id)
    query = apply_owner_scope(query, Opportunity.owner_id, db, user)
    opportunity = query.first()
    if not opportunity:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Opportunity not found")
    return opportunity


@router.get("", response_model=list[OpportunityResponse])
def list_opportunities(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    stage: OpportunityStage | None = None,
    owner_id: int | None = None,
    solution_type: str | None = Query(default=None, max_length=40),
    oem_vendor: str | None = Query(default=None, max_length=120),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    query = db.query(Opportunity)
    query = apply_owner_scope(query, Opportunity.owner_id, db, current_user)
    if stage:
        query = query.filter(Opportunity.stage == stage)
    if owner_id is not None:
        query = query.filter(Opportunity.owner_id == owner_id)
    if solution_type:
        query = query.filter(Opportunity.solution_type == solution_type.strip())
    if oem_vendor:
        query = query.filter(Opportunity.oem_vendor.ilike(f"%{oem_vendor.strip()}%"))
    return query.order_by(Opportunity.updated_at.desc()).offset(offset).limit(limit).all()


@router.post("", response_model=OpportunityResponse, status_code=status.HTTP_201_CREATED)
def create_opportunity(payload: OpportunityCreate, db: Annotated[Session, Depends(get_db)], current_user: Annotated[User, Depends(require_roles(*WRITE_ROLES))], request: Request):
    ensure_relationships(payload.company_id, payload.contact_id, db)
    values = payload.model_dump()
    owner_id = resolve_owner_or_error(db, current_user, values.pop("owner_id", None))
    opportunity = Opportunity(**values, owner_id=owner_id)
    db.add(opportunity)
    db.flush()
    if owner_id != current_user.id:
        record_audit(db, action="record.assigned", entity_type="opportunity", entity_id=opportunity.id, actor=current_user, details={"owner_id": owner_id}, ip_address=client_ip(request))
    owner = db.get(User, owner_id)
    if owner:
        notify(
            db,
            {owner.id} | manager_ids(db, owner),
            event="deal.created",
            title=f"New opportunity: {opportunity.name}",
            body=f"Value: {opportunity.amount or 'not set'}",
            kind="opportunity",
            entity_type="opportunity",
            entity_id=opportunity.id,
            link=f"/pipeline?deal={opportunity.id}",
            dedupe_hours=1,
        )
    db.commit()
    db.refresh(opportunity)
    return opportunity


@router.get("/renewals", response_model=list[PipelineCalendarItem])
def list_renewals_and_tenders(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    days: int = Query(180, ge=1, le=730),
):
    return upcoming_renewals_and_tenders(db, current_user, days=days)


@router.get("/{opportunity_id}", response_model=OpportunityResponse)
def read_opportunity(opportunity_id: int, db: Annotated[Session, Depends(get_db)], current_user: Annotated[User, Depends(get_current_user)]):
    return get_opportunity(opportunity_id, db, current_user)


@router.patch("/{opportunity_id}", response_model=OpportunityResponse)
def update_opportunity(opportunity_id: int, payload: OpportunityUpdate, db: Annotated[Session, Depends(get_db)], current_user: Annotated[User, Depends(require_roles(*WRITE_ROLES))], request: Request):
    opportunity = get_opportunity(opportunity_id, db, current_user)
    values = payload.model_dump(exclude_unset=True)
    previous_stage = opportunity.stage
    ensure_relationships(values.get("company_id", opportunity.company_id), values.get("contact_id", opportunity.contact_id), db)
    if "owner_id" in values:
        new_owner = resolve_owner_or_error(db, current_user, values.pop("owner_id"))
        if new_owner != opportunity.owner_id:
            previous_owner = opportunity.owner_id
            record_audit(db, action="record.reassigned", entity_type="opportunity", entity_id=opportunity.id, actor=current_user, details={"from": previous_owner, "to": new_owner}, ip_address=client_ip(request))
            opportunity.owner_id = new_owner
            owner = db.get(User, new_owner)
            if owner:
                from app.services.notifications import notify_assignment
                notify_assignment(db, "opportunity", opportunity.id, owner, previous_owner)
    for field, value in values.items():
        setattr(opportunity, field, value)
    if opportunity.stage in (OpportunityStage.WON, OpportunityStage.LOST) and opportunity.stage != previous_stage:
        owner = db.get(User, opportunity.owner_id) if opportunity.owner_id else None
        recipients = {owner.id} | manager_ids(db, owner) if owner else set()
        event = "deal.won" if opportunity.stage == OpportunityStage.WON else "deal.lost"
        notify(
            db,
            recipients,
            event=event,
            title=f"Deal {opportunity.stage.value}: {opportunity.name}",
            body=f"Value: {opportunity.amount or 'not set'}",
            kind="opportunity",
            entity_type="opportunity",
            entity_id=opportunity.id,
            link=f"/pipeline?deal={opportunity.id}",
            dedupe_hours=1,
        )
    db.commit()
    db.refresh(opportunity)
    return opportunity
