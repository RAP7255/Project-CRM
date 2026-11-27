from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_roles
from app.models.company import Company
from app.models.contact import Contact
from app.models.user import User, UserRole
from app.schemas.contact import ContactCreate, ContactResponse, ContactUpdate

router = APIRouter(prefix="/contacts")
write_access = Depends(require_roles(UserRole.ADMIN, UserRole.SALES_MANAGER, UserRole.SALES_REPRESENTATIVE))


def get_contact(contact_id: int, db: Session, user: User) -> Contact:
    query = db.query(Contact).filter(Contact.id == contact_id)
    if user.role not in (UserRole.ADMIN, UserRole.SALES_MANAGER): query = query.filter(Contact.owner_id == user.id)
    contact = query.first()
    if not contact: raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contact not found")
    return contact


@router.get("", response_model=list[ContactResponse])
def list_contacts(db: Annotated[Session, Depends(get_db)], current_user: Annotated[User, Depends(get_current_user)], search: str | None = None, limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)):
    query = db.query(Contact)
    if current_user.role not in (UserRole.ADMIN, UserRole.SALES_MANAGER): query = query.filter(Contact.owner_id == current_user.id)
    if search:
        term = f"%{search.strip()}%"
        query = query.filter(Contact.first_name.ilike(term) | Contact.last_name.ilike(term) | Contact.email.ilike(term))
    return query.order_by(Contact.created_at.desc()).offset(offset).limit(limit).all()


@router.post("", response_model=ContactResponse, status_code=status.HTTP_201_CREATED)
def create_contact(payload: ContactCreate, db: Annotated[Session, Depends(get_db)], current_user: Annotated[User, write_access]):
    if payload.company_id and not db.get(Company, payload.company_id): raise HTTPException(status_code=404, detail="Company not found")
    contact = Contact(**payload.model_dump(), owner_id=current_user.id)
    db.add(contact); db.commit(); db.refresh(contact)
    return contact


@router.get("/{contact_id}", response_model=ContactResponse)
def read_contact(contact_id: int, db: Annotated[Session, Depends(get_db)], current_user: Annotated[User, Depends(get_current_user)]):
    return get_contact(contact_id, db, current_user)


@router.patch("/{contact_id}", response_model=ContactResponse)
def update_contact(contact_id: int, payload: ContactUpdate, db: Annotated[Session, Depends(get_db)], current_user: Annotated[User, write_access]):
    contact = get_contact(contact_id, db, current_user)
    if payload.company_id and not db.get(Company, payload.company_id): raise HTTPException(status_code=404, detail="Company not found")
    for field, value in payload.model_dump(exclude_unset=True).items(): setattr(contact, field, value)
    db.commit(); db.refresh(contact)
    return contact
