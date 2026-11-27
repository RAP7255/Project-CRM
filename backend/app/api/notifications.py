from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.activity import Activity
from app.models.notification import Notification
from app.models.user import User
from app.schemas.notification import NotificationResponse

router = APIRouter(prefix="/notifications")


@router.get("", response_model=list[NotificationResponse])
def list_notifications(db: Annotated[Session, Depends(get_db)], current_user: Annotated[User, Depends(get_current_user)]):
    return db.query(Notification).filter(Notification.user_id == current_user.id).order_by(Notification.created_at.desc()).limit(50).all()


@router.post("/{notification_id}/read", response_model=NotificationResponse)
def mark_read(notification_id: int, db: Annotated[Session, Depends(get_db)], current_user: Annotated[User, Depends(get_current_user)]):
    item = db.query(Notification).filter(Notification.id == notification_id, Notification.user_id == current_user.id).first()
    if not item: raise HTTPException(status_code=404, detail="Notification not found")
    item.is_read = True; db.commit(); db.refresh(item)
    return item


@router.get("/reminders/due")
def due_reminders(db: Annotated[Session, Depends(get_db)], current_user: Annotated[User, Depends(get_current_user)]):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    return db.query(Activity).filter(Activity.owner_id == current_user.id, Activity.is_completed.is_(False), Activity.due_at.is_not(None), Activity.due_at <= now).order_by(Activity.due_at).limit(50).all()
