"""Send client email from the portal through an SMTP mailbox."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.access import visible_owner_ids
from app.core.audit import record_audit
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.email import EmailMessageRecord
from app.models.lead import Lead
from app.models.opportunity import Opportunity
from app.models.user import User
from app.schemas.mail import EmailList, EmailMessageResponse, EmailSendRequest
from app.services.email import get_provider

router = APIRouter(prefix="/mail")


def scoped_mail(db: Session, user: User):
    owners = visible_owner_ids(db, user)
    return db.query(EmailMessageRecord).filter(EmailMessageRecord.owner_id.in_(owners))


def parse_addresses(value: str | None) -> list[str]:
    if not value:
        return []
    return [part.strip() for part in value.replace(";", ",").split(",") if part.strip()]


def serialize(record: EmailMessageRecord) -> EmailMessageResponse:
    return EmailMessageResponse.model_validate(record)


@router.post("/send", response_model=EmailMessageResponse, status_code=status.HTTP_201_CREATED)
def send_email(
    payload: EmailSendRequest,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    owners = visible_owner_ids(db, current_user)
    if payload.lead_id is not None:
        lead = db.get(Lead, payload.lead_id)
        if not lead or lead.owner_id not in owners:
            raise HTTPException(status_code=404, detail="Lead not found")
    if payload.opportunity_id is not None:
        deal = db.get(Opportunity, payload.opportunity_id)
        if not deal or deal.owner_id not in owners:
            raise HTTPException(status_code=404, detail="Opportunity not found")

    record = EmailMessageRecord(
        owner_id=current_user.id,
        recipient_email=payload.recipient_email,
        cc=payload.cc,
        bcc=payload.bcc,
        subject=payload.subject,
        body=payload.body,
        status="queued",
        lead_id=payload.lead_id,
        opportunity_id=payload.opportunity_id,
    )
    db.add(record)
    db.flush()

    cc_list = parse_addresses(payload.cc)
    bcc_list = parse_addresses(payload.bcc)
    recipients = [payload.recipient_email, *cc_list, *bcc_list]
    try:
        provider = get_provider()
        provider_message_id = provider.send(recipients, payload.subject, payload.body, cc_list)
        record.status = "sent"
        record.provider_message_id = provider_message_id
        record.sent_at = datetime.utcnow()
    except Exception as error:  # noqa: BLE001 - delivery failures are recorded, not raised
        record.status = "failed"
        record.error = str(error)[:1000]

    record_audit(
        db,
        action="mail.sent",
        entity_type="email",
        entity_id=record.id,
        actor=current_user,
        details={
            "recipient_email": record.recipient_email,
            "subject_length": len(record.subject),
            "body_length": len(record.body),
            "lead_id": record.lead_id,
            "status": record.status,
            "employee_id": current_user.employee_id,
        },
    )
    db.commit()
    db.refresh(record)
    return serialize(record)


@router.get("/messages", response_model=EmailList)
def list_messages(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    records = scoped_mail(db, current_user).order_by(EmailMessageRecord.created_at.desc()).offset(offset).limit(limit).all()
    return EmailList(items=[serialize(record) for record in records], limit=limit, offset=offset)


@router.get("/messages/{message_id}", response_model=EmailMessageResponse)
def read_message(
    message_id: int,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    record = scoped_mail(db, current_user).filter(EmailMessageRecord.id == message_id).first()
    if not record:
        raise HTTPException(status_code=404, detail="Email not found")
    return serialize(record)


@router.get("/whatsapp-status")
def whatsapp_status():
    return {"enabled": False, "message": "WhatsApp integration is planned for a future release."}
