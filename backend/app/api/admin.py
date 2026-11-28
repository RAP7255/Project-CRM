from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.core.security import hash_password
from app.models.team import Team
from app.models.user import User, UserRole
from app.schemas.admin import AdminUserCreate, AdminUserResponse, AdminUserUpdate, TeamCreate, TeamResponse, TeamUpdate

router = APIRouter(prefix="/admin")
it_admin = Depends(require_roles(*UserRole.USER_ADMIN_ROLES))


def validate_role(role: str) -> None:
    if role not in UserRole.ALL:
        raise HTTPException(status_code=422, detail="Invalid role")


def validate_assignments(team_id: int | None, manager_id: int | None, db: Session, user_id: int | None = None) -> None:
    if team_id is not None and not db.get(Team, team_id):
        raise HTTPException(status_code=404, detail="Team not found")
    if manager_id is not None:
        manager = db.get(User, manager_id)
        if not manager or not manager.is_active:
            raise HTTPException(status_code=404, detail="Active manager not found")
        if manager_id == user_id:
            raise HTTPException(status_code=422, detail="A user cannot be their own manager")


@router.get("/users", response_model=list[AdminUserResponse])
def list_users(db: Annotated[Session, Depends(get_db)], _: Annotated[User, it_admin], active_only: bool = False, limit: int = Query(100, ge=1, le=500)):
    query = db.query(User)
    if active_only:
        query = query.filter(User.is_active.is_(True))
    return query.order_by(User.full_name).limit(limit).all()


@router.post("/users", response_model=AdminUserResponse, status_code=status.HTTP_201_CREATED)
def create_user(payload: AdminUserCreate, db: Annotated[Session, Depends(get_db)], _: Annotated[User, it_admin]):
    email = payload.email.strip().lower()
    validate_role(payload.role)
    validate_assignments(payload.team_id, payload.manager_id, db)
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="Email is already registered")
    user = User(email=email, full_name=payload.full_name.strip(), hashed_password=hash_password(payload.password), role=payload.role, team_id=payload.team_id, manager_id=payload.manager_id)
    db.add(user); db.commit(); db.refresh(user)
    return user


@router.patch("/users/{user_id}", response_model=AdminUserResponse)
def update_user(user_id: int, payload: AdminUserUpdate, db: Annotated[Session, Depends(get_db)], _: Annotated[User, it_admin]):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    values = payload.model_dump(exclude_unset=True)
    if "role" in values:
        validate_role(values["role"])
    validate_assignments(values.get("team_id", user.team_id), values.get("manager_id", user.manager_id), db, user.id)
    for field, value in values.items():
        setattr(user, field, value.strip() if field == "full_name" else value)
    db.commit(); db.refresh(user)
    return user


@router.get("/teams", response_model=list[TeamResponse])
def list_teams(db: Annotated[Session, Depends(get_db)], _: Annotated[User, it_admin]):
    return db.query(Team).order_by(Team.name).all()


@router.post("/teams", response_model=TeamResponse, status_code=status.HTTP_201_CREATED)
def create_team(payload: TeamCreate, db: Annotated[Session, Depends(get_db)], _: Annotated[User, it_admin]):
    if db.query(Team).filter(Team.name == payload.name.strip()).first():
        raise HTTPException(status_code=409, detail="Team name already exists")
    team = Team(name=payload.name.strip(), department=payload.department.strip() if payload.department else None)
    db.add(team); db.commit(); db.refresh(team)
    return team


@router.patch("/teams/{team_id}", response_model=TeamResponse)
def update_team(team_id: int, payload: TeamUpdate, db: Annotated[Session, Depends(get_db)], _: Annotated[User, it_admin]):
    team = db.get(Team, team_id)
    if not team:
        raise HTTPException(status_code=404, detail="Team not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(team, field, value.strip() if isinstance(value, str) else value)
    db.commit(); db.refresh(team)
    return team
