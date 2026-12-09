import asyncio
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from sqlalchemy.orm import Session

from app.core.access import WRITE_ROLES, resolve_owner
from app.core.database import SessionLocal, get_db
from app.core.dependencies import authenticate_token, get_current_user, require_roles
from app.models.activity import Activity, ActivityType, ActivityVisibility
from app.models.company import Company
from app.models.contact import Contact
from app.models.lead import Lead
from app.models.notification import Notification, NotificationPreference
from app.models.opportunity import Opportunity
from app.models.user import User, UserRole
from app.schemas.notification import (
    DigestResult,
    NotificationPreferenceItem,
    NotificationPreferenceResponse,
    NotificationResponse,
    ReminderCreate,
    ScanResult,
)
from app.services.notifications import (
    DEFAULT_CHANNELS,
    EVENTS,
    manager_ids,
    notify,
    scan_overdue_and_stalled,
    send_digests,
)

router = APIRouter(prefix="/notifications")
ws_router = APIRouter()


@router.get("", response_model=list[NotificationResponse])
def list_notifications(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    unread_only: bool = False,
    limit: int = Query(50, ge=1, le=200),
):
    query = db.query(Notification).filter(Notification.user_id == current_user.id)
    if unread_only:
        query = query.filter(Notification.is_read.is_(False))
    return query.order_by(Notification.created_at.desc()).limit(limit).all()


@router.get("/unread-count")
def unread_count(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    count = db.query(Notification).filter(Notification.user_id == current_user.id, Notification.is_read.is_(False)).count()
    return {"unread": count}


@router.post("/{notification_id}/read", response_model=NotificationResponse)
def mark_read(notification_id: int, db: Annotated[Session, Depends(get_db)], current_user: Annotated[User, Depends(get_current_user)]):
    item = db.query(Notification).filter(Notification.id == notification_id, Notification.user_id == current_user.id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Notification not found")
    item.is_read = True
    db.commit()
    db.refresh(item)
    return item


@router.post("/read-all")
def mark_all_read(db: Annotated[Session, Depends(get_db)], current_user: Annotated[User, Depends(get_current_user)]):
    updated = (
        db.query(Notification)
        .filter(Notification.user_id == current_user.id, Notification.is_read.is_(False))
        .update({Notification.is_read: True})
    )
    db.commit()
    return {"updated": updated}


@router.delete("/{notification_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_notification(notification_id: int, db: Annotated[Session, Depends(get_db)], current_user: Annotated[User, Depends(get_current_user)]):
    item = db.query(Notification).filter(Notification.id == notification_id, Notification.user_id == current_user.id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Notification not found")
    db.delete(item)
    db.commit()


@router.get("/reminders/due")
def due_reminders(db: Annotated[Session, Depends(get_db)], current_user: Annotated[User, Depends(get_current_user)]):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    return db.query(Activity).filter(Activity.owner_id == current_user.id, Activity.is_completed.is_(False), Activity.due_at.is_not(None), Activity.due_at <= now).order_by(Activity.due_at).limit(50).all()


@router.post("/reminders", status_code=status.HTTP_201_CREATED)
def create_shared_reminder(
    payload: ReminderCreate,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles(*WRITE_ROLES))],
):
    if payload.lead_id and not db.get(Lead, payload.lead_id):
        raise HTTPException(status_code=404, detail="Lead not found")
    if payload.contact_id and not db.get(Contact, payload.contact_id):
        raise HTTPException(status_code=404, detail="Contact not found")
    if payload.opportunity_id and not db.get(Opportunity, payload.opportunity_id):
        raise HTTPException(status_code=404, detail="Opportunity not found")
    try:
        owner_id = resolve_owner(db, current_user, payload.owner_id)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    activity = Activity(
        type=ActivityType.FOLLOW_UP,
        subject=payload.subject.strip(),
        description=payload.message,
        due_at=payload.due_at,
        follow_up_at=payload.due_at,
        lead_id=payload.lead_id,
        contact_id=payload.contact_id,
        opportunity_id=payload.opportunity_id,
        owner_id=owner_id,
        visibility=ActivityVisibility.SHARED.value,
    )
    db.add(activity)
    db.flush()
    owner = db.get(User, owner_id)
    recipients = {owner_id}
    if owner:
        recipients |= manager_ids(db, owner)
    created = notify(
        db,
        recipients - {current_user.id},
        event="reminder.created",
        title=f"Reminder: {activity.subject}",
        body=f"Due {activity.due_at:%d %b %Y %H:%M}",
        kind="reminder",
        entity_type="activity",
        entity_id=activity.id,
        link=f"/activities?activity={activity.id}",
        dedupe_hours=1,
    )
    db.commit()
    return {"activity_id": activity.id, "owner_id": owner_id, "notified": len(created)}


def _preference_matrix(db: Session, user_id: int) -> list[NotificationPreferenceResponse]:
    rows = {
        (preference.event, preference.channel): preference.enabled
        for preference in db.query(NotificationPreference).filter(NotificationPreference.user_id == user_id).all()
    }
    return [
        NotificationPreferenceResponse(
            event=event,
            channel=channel,
            enabled=rows.get((event, channel), DEFAULT_CHANNELS.get(channel, False)),
            label=EVENTS[event]["label"],
        )
        for event in EVENTS
        for channel in ("in_app", "email")
    ]


@router.get("/preferences", response_model=list[NotificationPreferenceResponse])
def get_preferences(db: Annotated[Session, Depends(get_db)], current_user: Annotated[User, Depends(get_current_user)]):
    return _preference_matrix(db, current_user.id)


@router.put("/preferences", response_model=list[NotificationPreferenceResponse])
def update_preferences(
    payload: list[NotificationPreferenceItem],
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    for item in payload:
        if item.event not in EVENTS:
            raise HTTPException(status_code=422, detail=f"Unknown notification event: {item.event}")
        preference = (
            db.query(NotificationPreference)
            .filter(
                NotificationPreference.user_id == current_user.id,
                NotificationPreference.event == item.event,
                NotificationPreference.channel == item.channel,
            )
            .first()
        )
        if preference:
            preference.enabled = item.enabled
        else:
            db.add(NotificationPreference(user_id=current_user.id, event=item.event, channel=item.channel, enabled=item.enabled))
    db.commit()
    return _preference_matrix(db, current_user.id)


@router.post("/scan", response_model=ScanResult)
def run_scan(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(require_roles(UserRole.ADMIN, UserRole.SALES_ADMIN, UserRole.SALES_MANAGER))],
):
    result = scan_overdue_and_stalled(db)
    db.commit()
    return ScanResult(**result)


@router.post("/digests/run", response_model=DigestResult)
def run_digest(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(require_roles(UserRole.ADMIN, UserRole.SALES_ADMIN))],
    period: str = Query("daily", pattern="^(daily|weekly)$"),
):
    result = send_digests(db, period)
    db.commit()
    return DigestResult(**result)


@ws_router.websocket("/ws/notifications")
async def notifications_socket(websocket: WebSocket, token: str = Query(...)):
    db = SessionLocal()
    try:
        user = authenticate_token(token, db)
        user_id = user.id if user else None
        unread = (
            db.query(Notification).filter(Notification.user_id == user_id, Notification.is_read.is_(False)).count()
            if user_id
            else 0
        )
        last_id = (
            db.query(Notification.id).filter(Notification.user_id == user_id).order_by(Notification.id.desc()).limit(1).scalar()
            if user_id
            else 0
        ) or 0
    finally:
        db.close()

    if not user_id:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await websocket.accept()
    await websocket.send_json({"type": "connected", "unread": unread})
    try:
        while True:
            await asyncio.sleep(3)
            db = SessionLocal()
            try:
                items = (
                    db.query(Notification)
                    .filter(Notification.user_id == user_id, Notification.id > last_id)
                    .order_by(Notification.id.asc())
                    .limit(20)
                    .all()
                )
                payloads = [
                    {
                        "type": "notification",
                        "id": item.id,
                        "title": item.title,
                        "body": item.body,
                        "event": item.event,
                        "severity": item.severity,
                        "link": item.link,
                        "entity_type": item.entity_type,
                        "entity_id": item.entity_id,
                        "created_at": item.created_at.isoformat(),
                    }
                    for item in items
                ]
                if items:
                    last_id = items[-1].id
            finally:
                db.close()
            for payload in payloads:
                await websocket.send_json(payload)
    except (WebSocketDisconnect, RuntimeError):
        return
