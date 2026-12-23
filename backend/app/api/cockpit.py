from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.models.user import User, UserRole
from app.schemas.cockpit import CockpitResponse
from app.services.cockpit import build_cockpit

router = APIRouter(prefix="/cockpit")


@router.get("", response_model=CockpitResponse)
def get_cockpit(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles(*UserRole.SALES_OVERSIGHT_ROLES))],
):
    return build_cockpit(db, current_user)
