import hashlib
import os
import uuid
from datetime import datetime
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.access import (
    WRITE_ROLES,
    apply_activity_visibility,
    apply_owner_scope,
    resolve_owner,
)
from app.core.audit import client_ip, record_audit
from app.core.config import get_settings
from app.core.database import get_db
from app.core.dependencies import get_current_user, require_roles
from app.models.activity import Activity, ActivityVisibility, Attachment
from app.models.company import Company
from app.models.contact import Contact
from app.models.lead import Lead
from app.models.opportunity import Opportunity
from app.models.user import User, UserRole
from app.schemas.activity import ActivityCreate, ActivityResponse, ActivityUpdate, AttachmentResponse
from app.services.notifications import manager_ids, notify

router = APIRouter(prefix="/activities")

ALLOWED_EXTENSIONS = {
    ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".txt", ".csv",
    ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
}


def resolve_owner_or_error(db: Session, user: User, owner_id: int | None) -> int:
    try:
        return resolve_owner(db, user, owner_id)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error


def validate_links(values: dict, db: Session) -> None:
    if values.get("lead_id") and not db.get(Lead, values["lead_id"]):
        raise HTTPException(status_code=404, detail="Lead not found")
    if values.get("contact_id") and not db.get(Contact, values["contact_id"]):
        raise HTTPException(status_code=404, detail="Contact not found")
    if values.get("opportunity_id") and not db.get(Opportunity, values["opportunity_id"]):
        raise HTTPException(status_code=404, detail="Opportunity not found")
    if values.get("company_id") and not db.get(Company, values["company_id"]):
        raise HTTPException(status_code=404, detail="Company not found")


def get_activity(activity_id: int, db: Session, user: User) -> Activity:
    query = db.query(Activity).filter(Activity.id == activity_id)
    query = apply_owner_scope(query, Activity.owner_id, db, user)
    query = apply_activity_visibility(query, Activity, user)
    activity = query.first()
    if not activity:
        raise HTTPException(status_code=404, detail="Activity not found")
    return activity


@router.get("", response_model=list[ActivityResponse])
def list_activities(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    lead_id: int | None = None,
    contact_id: int | None = None,
    opportunity_id: int | None = None,
    company_id: int | None = None,
    visibility: ActivityVisibility | None = None,
    limit: int = Query(100, ge=1, le=200),
):
    query = db.query(Activity)
    query = apply_owner_scope(query, Activity.owner_id, db, current_user)
    query = apply_activity_visibility(query, Activity, current_user)
    if lead_id:
        query = query.filter(Activity.lead_id == lead_id)
    if contact_id:
        query = query.filter(Activity.contact_id == contact_id)
    if opportunity_id:
        query = query.filter(Activity.opportunity_id == opportunity_id)
    if company_id:
        query = query.filter(Activity.company_id == company_id)
    if visibility:
        query = query.filter(Activity.visibility == visibility.value)
    return query.order_by(Activity.created_at.desc()).limit(limit).all()


@router.post("", response_model=ActivityResponse, status_code=status.HTTP_201_CREATED)
def create_activity(
    payload: ActivityCreate,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles(*WRITE_ROLES))],
    request: Request,
):
    values = payload.model_dump()
    validate_links(values, db)
    owner_id = resolve_owner_or_error(db, current_user, values.pop("owner_id", None))
    if values.get("visibility") == ActivityVisibility.PRIVATE and owner_id != current_user.id:
        raise HTTPException(status_code=422, detail="Private notes can only be authored for yourself")
    values["visibility"] = values["visibility"].value if isinstance(values.get("visibility"), ActivityVisibility) else values.get("visibility", "shared")
    values.setdefault("interaction_at", values.get("interaction_at") or datetime.utcnow())
    activity = Activity(**values, owner_id=owner_id)
    db.add(activity)
    db.flush()
    if owner_id != current_user.id:
        record_audit(db, action="record.assigned", entity_type="activity", entity_id=activity.id, actor=current_user, details={"owner_id": owner_id}, ip_address=client_ip(request))
        owner = db.get(User, owner_id)
        if owner:
            notify(
                db,
                {owner.id} | manager_ids(db, owner),
                event="reminder.created",
                title=f"New {activity.type.value.replace('_', ' ')} assigned: {activity.subject}",
                body=f"Due {activity.due_at:%d %b %Y %H:%M}" if activity.due_at else None,
                kind="reminder",
                entity_type="activity",
                entity_id=activity.id,
                link=f"/activities?activity={activity.id}",
                dedupe_hours=1,
            )
    db.commit()
    db.refresh(activity)
    return activity


@router.get("/{activity_id}", response_model=ActivityResponse)
def read_activity(
    activity_id: int,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    return get_activity(activity_id, db, current_user)


@router.patch("/{activity_id}", response_model=ActivityResponse)
def update_activity(
    activity_id: int,
    payload: ActivityUpdate,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles(*WRITE_ROLES))],
    request: Request,
):
    activity = get_activity(activity_id, db, current_user)
    values = payload.model_dump(exclude_unset=True)
    validate_links({**{key: getattr(activity, key) for key in ("lead_id", "contact_id", "opportunity_id", "company_id")}, **values}, db)
    if values.get("visibility") is not None:
        values["visibility"] = values["visibility"].value if isinstance(values["visibility"], ActivityVisibility) else values["visibility"]
    if "owner_id" in values:
        new_owner = resolve_owner_or_error(db, current_user, values.pop("owner_id"))
        if new_owner != activity.owner_id:
            if activity.visibility == ActivityVisibility.PRIVATE.value:
                raise HTTPException(status_code=422, detail="Private notes cannot be reassigned")
            record_audit(db, action="record.reassigned", entity_type="activity", entity_id=activity.id, actor=current_user, details={"from": activity.owner_id, "to": new_owner}, ip_address=client_ip(request))
            activity.owner_id = new_owner
    for field, value in values.items():
        setattr(activity, field, value)
    if values.get("is_completed") is True and not activity.completed_at:
        activity.completed_at = datetime.utcnow()
    if values.get("is_completed") is False:
        activity.completed_at = None
    db.commit()
    db.refresh(activity)
    return activity


@router.get("/{activity_id}/attachments", response_model=list[AttachmentResponse])
def list_attachments(
    activity_id: int,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    get_activity(activity_id, db, current_user)
    return db.query(Attachment).filter(Attachment.activity_id == activity_id).order_by(Attachment.created_at).all()


@router.post("/{activity_id}/attachments", response_model=AttachmentResponse, status_code=status.HTTP_201_CREATED)
async def upload_attachment(
    activity_id: int,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles(*WRITE_ROLES))],
    request: Request,
    file: UploadFile = File(...),
):
    activity = get_activity(activity_id, db, current_user)
    settings = get_settings()
    original_name = os.path.basename(file.filename or "attachment")[:255]
    extension = Path(original_name).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=415, detail="File type is not allowed")
    max_bytes = settings.attachment_max_mb * 1024 * 1024
    contents = bytearray()
    while chunk := await file.read(1024 * 1024):
        contents.extend(chunk)
        if len(contents) > max_bytes:
            raise HTTPException(status_code=413, detail=f"File exceeds the {settings.attachment_max_mb} MB limit")
    if not contents:
        raise HTTPException(status_code=422, detail="File is empty")

    upload_dir = Path(settings.attachment_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex}{extension}"
    (upload_dir / stored_name).write_bytes(contents)
    attachment = Attachment(
        activity_id=activity.id,
        uploaded_by_id=current_user.id,
        original_name=original_name,
        stored_name=stored_name,
        content_type=file.content_type,
        size_bytes=len(contents),
        checksum=hashlib.sha256(contents).hexdigest(),
    )
    db.add(attachment)
    record_audit(
        db,
        action="attachment.uploaded",
        entity_type="activity",
        entity_id=activity.id,
        actor=current_user,
        details={"filename": original_name, "size": len(contents)},
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(attachment)
    return attachment


@router.get("/attachments/{attachment_id}/download")
def download_attachment(
    attachment_id: int,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    attachment = db.get(Attachment, attachment_id)
    if not attachment:
        raise HTTPException(status_code=404, detail="Attachment not found")
    get_activity(attachment.activity_id, db, current_user)
    path = Path(get_settings().attachment_dir) / attachment.stored_name
    if not path.exists():
        raise HTTPException(status_code=404, detail="Attachment file is missing")
    return FileResponse(path, media_type=attachment.content_type or "application/octet-stream", filename=attachment.original_name)


@router.delete("/attachments/{attachment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_attachment(
    attachment_id: int,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles(*WRITE_ROLES))],
    request: Request,
):
    attachment = db.get(Attachment, attachment_id)
    if not attachment:
        raise HTTPException(status_code=404, detail="Attachment not found")
    activity = get_activity(attachment.activity_id, db, current_user)
    if current_user.id not in (attachment.uploaded_by_id, activity.owner_id) and current_user.role not in (UserRole.ADMIN, UserRole.SALES_ADMIN):
        raise HTTPException(status_code=403, detail="You cannot delete this attachment")
    path = Path(get_settings().attachment_dir) / attachment.stored_name
    if path.exists():
        path.unlink()
    record_audit(db, action="attachment.deleted", entity_type="activity", entity_id=activity.id, actor=current_user, details={"filename": attachment.original_name}, ip_address=client_ip(request))
    db.delete(attachment)
    db.commit()
