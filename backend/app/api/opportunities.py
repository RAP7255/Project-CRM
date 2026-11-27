from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_roles
from app.models.company import Company
from app.models.contact import Contact
from app.models.opportunity import Opportunity, OpportunityStage
from app.models.user import User, UserRole
from app.schemas.opportunity import OpportunityCreate, OpportunityResponse, OpportunityUpdate

router = APIRouter(prefix="/opportunities")
write_access = Depends(require_roles(UserRole.ADMIN, UserRole.SALES_MANAGER, UserRole.SALES_REPRESENTATIVE))


def ensure_relationships(company_id: int | None, contact_id: int | None, db: Session) -> None:
    if company_id and not db.get(Company, company_id):
        raise HTTPException(status_code=404, detail="Company not found")
    if contact_id and not db.get(Contact, contact_id):
        raise HTTPException(status_code=404, detail="Contact not found")


def get_opportunity(opportunity_id: int, db: Session, user: User) -> Opportunity:
    query = db.query(Opportunity).filter(Opportunity.id == opportunity_id)
    if user.role not in (UserRole.ADMIN, UserRole.SALES_MANAGER):
        query = query.filter(Opportunity.owner_id == user.id)
    opportunity = query.first()
    if not opportunity:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Opportunity not found")
    return opportunity


@router.get("", response_model=list[OpportunityResponse])
def list_opportunities(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    stage: OpportunityStage | None = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    query = db.query(Opportunity)
    if current_user.role not in (UserRole.ADMIN, UserRole.SALES_MANAGER):
        query = query.filter(Opportunity.owner_id == current_user.id)
    if stage:
        query = query.filter(Opportunity.stage == stage)
    return query.order_by(Opportunity.updated_at.desc()).offset(offset).limit(limit).all()


@router.post("", response_model=OpportunityResponse, status_code=status.HTTP_201_CREATED)
def create_opportunity(payload: OpportunityCreate, db: Annotated[Session, Depends(get_db)], current_user: Annotated[User, write_access]):
    ensure_relationships(payload.company_id, payload.contact_id, db)
    opportunity = Opportunity(**payload.model_dump(), owner_id=current_user.id)
    db.add(opportunity); db.commit(); db.refresh(opportunity)
    return opportunity


@router.get("/{opportunity_id}", response_model=OpportunityResponse)
def read_opportunity(opportunity_id: int, db: Annotated[Session, Depends(get_db)], current_user: Annotated[User, Depends(get_current_user)]):
    return get_opportunity(opportunity_id, db, current_user)


@router.patch("/{opportunity_id}", response_model=OpportunityResponse)
def update_opportunity(opportunity_id: int, payload: OpportunityUpdate, db: Annotated[Session, Depends(get_db)], current_user: Annotated[User, write_access]):
    opportunity = get_opportunity(opportunity_id, db, current_user)
    values = payload.model_dump(exclude_unset=True)
    ensure_relationships(values.get("company_id", opportunity.company_id), values.get("contact_id", opportunity.contact_id), db)
    for field, value in values.items(): setattr(opportunity, field, value)
    db.commit(); db.refresh(opportunity)
    return opportunity
