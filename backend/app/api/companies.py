from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_roles
from app.models.company import Company
from app.models.user import User, UserRole
from app.schemas.company import CompanyCreate, CompanyResponse, CompanyUpdate

router = APIRouter(prefix="/companies")
write_access = Depends(require_roles(UserRole.ADMIN, UserRole.SALES_MANAGER, UserRole.SALES_REPRESENTATIVE))


def get_company(company_id: int, db: Session) -> Company:
    company = db.get(Company, company_id)
    if not company:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company not found")
    return company


@router.get("", response_model=list[CompanyResponse])
def list_companies(db: Annotated[Session, Depends(get_db)], search: str | None = None, limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)):
    query = db.query(Company)
    if search:
        query = query.filter(Company.name.ilike(f"%{search.strip()}%"))
    return query.order_by(Company.name).offset(offset).limit(limit).all()


@router.post("", response_model=CompanyResponse, status_code=status.HTTP_201_CREATED)
def create_company(payload: CompanyCreate, db: Annotated[Session, Depends(get_db)], _: Annotated[User, write_access]):
    company = Company(**payload.model_dump())
    db.add(company); db.commit(); db.refresh(company)
    return company


@router.get("/{company_id}", response_model=CompanyResponse)
def read_company(company_id: int, db: Annotated[Session, Depends(get_db)], _: Annotated[User, Depends(get_current_user)]):
    return get_company(company_id, db)


@router.patch("/{company_id}", response_model=CompanyResponse)
def update_company(company_id: int, payload: CompanyUpdate, db: Annotated[Session, Depends(get_db)], _: Annotated[User, write_access]):
    company = get_company(company_id, db)
    for field, value in payload.model_dump(exclude_unset=True).items(): setattr(company, field, value)
    db.commit(); db.refresh(company)
    return company
