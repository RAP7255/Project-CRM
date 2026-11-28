from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.core.access import WRITE_ROLES, apply_owner_scope, resolve_owner
from app.core.audit import client_ip, record_audit
from app.core.database import get_db
from app.core.dependencies import get_current_user, require_roles
from app.models.company import Company
from app.models.contact import Contact
from app.models.user import User
from app.schemas.contact import ContactCreate, ContactResponse, ContactUpdate

router = APIRouter(prefix="/contacts")


def resolve_owner_or_error(db: Session, user: User, owner_id: int | None) -> int:
    try:
        return resolve_owner(db, user, owner_id)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error


def get_contact(contact_id: int, db: Session, user: User) -> Contact:
    query = db.query(Contact).filter(Contact.id == contact_id)
    query = apply_owner_scope(query, Contact.owner_id, db, user)
    contact = query.first()
    if not contact:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contact not found")
    return contact


@router.get("", response_model=list[ContactResponse])
def list_contacts(db: Annotated[Session, Depends(get_db)], current_user: Annotated[User, Depends(get_current_user)], search: str | None = None, owner_id: int | None = None, limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)):
    query = db.query(Contact)
    query = apply_owner_scope(query, Contact.owner_id, db, current_user)
    if owner_id is not None:
        query = query.filter(Contact.owner_id == owner_id)
    if search:
        term = f"%{search.strip()}%"
        query = query.filter(Contact.first_name.ilike(term) | Contact.last_name.ilike(term) | Contact.email.ilike(term))
    return query.order_by(Contact.created_at.desc()).offset(offset).limit(limit).all()


@router.post("", response_model=ContactResponse, status_code=status.HTTP_201_CREATED)
def create_contact(payload: ContactCreate, db: Annotated[Session, Depends(get_db)], current_user: Annotated[User, Depends(require_roles(*WRITE_ROLES))], request: Request):
    if payload.company_id and not db.get(Company, payload.company_id):
        raise HTTPException(status_code=404, detail="Company not found")
    values = payload.model_dump()
    owner_id = resolve_owner_or_error(db, current_user, values.pop("owner_id", None))
    contact = Contact(**values, owner_id=owner_id)
    db.add(contact)
    db.flush()
    if owner_id != current_user.id:
        record_audit(db, action="record.assigned", entity_type="contact", entity_id=contact.id, actor=current_user, details={"owner_id": owner_id}, ip_address=client_ip(request))
    db.commit()
    db.refresh(contact)
    return contact


@router.get("/{contact_id}", response_model=ContactResponse)
def read_contact(contact_id: int, db: Annotated[Session, Depends(get_db)], current_user: Annotated[User, Depends(get_current_user)]):
    return get_contact(contact_id, db, current_user)


@router.patch("/{contact_id}", response_model=ContactResponse)
def update_contact(contact_id: int, payload: ContactUpdate, db: Annotated[Session, Depends(get_db)], current_user: Annotated[User, Depends(require_roles(*WRITE_ROLES))], request: Request):
    contact = get_contact(contact_id, db, current_user)
    values = payload.model_dump(exclude_unset=True)
    if values.get("company_id") and not db.get(Company, values["company_id"]):
        raise HTTPException(status_code=404, detail="Company not found")
    if "owner_id" in values:
        new_owner = resolve_owner_or_error(db, current_user, values.pop("owner_id"))
        if new_owner != contact.owner_id:
            record_audit(db, action="record.reassigned", entity_type="contact", entity_id=contact.id, actor=current_user, details={"from": contact.owner_id, "to": new_owner}, ip_address=client_ip(request))
            contact.owner_id = new_owner
    for field, value in values.items():
        setattr(contact, field, value)
    db.commit()
    db.refresh(contact)
    return contact
