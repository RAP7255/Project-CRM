from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_roles
from app.models.lead import Lead, LeadStatus
from app.models.user import User, UserRole
from app.schemas.lead import LeadCreate, LeadResponse, LeadUpdate

router = APIRouter(prefix="/leads")


def get_lead_for_user(lead_id: int, db: Session, user: User) -> Lead:
    query = db.query(Lead).filter(Lead.id == lead_id, Lead.is_archived.is_(False))
    if user.role not in (UserRole.ADMIN, UserRole.SALES_MANAGER):
        query = query.filter(Lead.owner_id == user.id)
    lead = query.first()
    if not lead:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead not found")
    return lead


@router.get("", response_model=list[LeadResponse])
def list_leads(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    status_filter: Annotated[LeadStatus | None, Query(alias="status")] = None,
    search: str | None = None,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    query = db.query(Lead).filter(Lead.is_archived.is_(False))
    if current_user.role not in (UserRole.ADMIN, UserRole.SALES_MANAGER):
        query = query.filter(Lead.owner_id == current_user.id)
    if status_filter:
        query = query.filter(Lead.status == status_filter)
    if search:
        term = f"%{search.strip()}%"
        query = query.filter((Lead.first_name.ilike(term)) | (Lead.last_name.ilike(term)) | (Lead.email.ilike(term)))
    return query.order_by(Lead.created_at.desc()).offset(offset).limit(limit).all()


@router.post("", response_model=LeadResponse, status_code=status.HTTP_201_CREATED)
def create_lead(
    payload: LeadCreate,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[
        User,
        Depends(require_roles(UserRole.ADMIN, UserRole.SALES_MANAGER, UserRole.SALES_REPRESENTATIVE)),
    ],
):
    lead = Lead(**payload.model_dump(), owner_id=current_user.id)
    db.add(lead)
    db.commit()
    db.refresh(lead)
    return lead


@router.get("/{lead_id}", response_model=LeadResponse)
def get_lead(
    lead_id: int,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    return get_lead_for_user(lead_id, db, current_user)


@router.patch("/{lead_id}", response_model=LeadResponse)
def update_lead(
    lead_id: int,
    payload: LeadUpdate,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[
        User,
        Depends(require_roles(UserRole.ADMIN, UserRole.SALES_MANAGER, UserRole.SALES_REPRESENTATIVE)),
    ],
):
    lead = get_lead_for_user(lead_id, db, current_user)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(lead, field, value)
    db.commit()
    db.refresh(lead)
    return lead


@router.delete("/{lead_id}", status_code=status.HTTP_204_NO_CONTENT)
def archive_lead(
    lead_id: int,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[
        User,
        Depends(require_roles(UserRole.ADMIN, UserRole.SALES_MANAGER, UserRole.SALES_REPRESENTATIVE)),
    ],
):
    lead = get_lead_for_user(lead_id, db, current_user)
    lead.is_archived = True
    db.commit()
