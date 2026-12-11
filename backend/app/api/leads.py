from typing import Annotated

import csv
import io
import math
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core.access import WRITE_ROLES, apply_owner_scope, resolve_owner
from app.core.audit import client_ip, record_audit
from app.core.database import get_db
from app.core.dependencies import get_current_user, require_roles
from app.core.rate_limit import limiter
from app.models.lead import Lead, LeadStatus
from app.models.opportunity import Opportunity
from app.models.user import User
from app.schemas.lead import (
    DuplicateLeadList,
    LeadConvertRequest,
    LeadConvertResponse,
    LeadCreate,
    LeadMergeRequest,
    LeadMergeResponse,
    LeadResponse,
    LeadUpdate,
)
from app.services.lead_duplicates import find_duplicate_leads, merge_leads
from app.services.notifications import manager_ids, notify_assignment, notify_client_created, notify

router = APIRouter(prefix="/leads")

# Exports are capped so one request cannot stream the whole database, and they
# are throttled per user because each export is a bulk read of customer data.
EXPORT_MAX_ROWS = 5000
EXPORT_LIMIT_PER_MINUTE = 6

# Canonical progression. A move to an earlier stage, or away from a terminal
# stage, is a reversal and is escalated to the agent's manager.
STATUS_ORDER = {
    LeadStatus.NEW: 0,
    LeadStatus.CONTACTED: 1,
    LeadStatus.QUALIFIED: 2,
    LeadStatus.CONVERTED: 3,
}


def is_status_reversal(previous: LeadStatus, new: LeadStatus) -> bool:
    if previous == new:
        return False
    if new == LeadStatus.LOST:
        return previous != LeadStatus.NEW
    if previous == LeadStatus.CONVERTED:
        return True
    return STATUS_ORDER.get(new, -1) < STATUS_ORDER.get(previous, -1)


def get_lead_for_user(lead_id: int, db: Session, user: User) -> Lead:
    query = db.query(Lead).filter(Lead.id == lead_id, Lead.is_archived.is_(False))
    query = apply_owner_scope(query, Lead.owner_id, db, user)
    lead = query.first()
    if not lead:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead not found")
    return lead


def resolve_owner_or_error(db: Session, user: User, owner_id: int | None) -> int:
    try:
        return resolve_owner(db, user, owner_id)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error


@router.get("", response_model=list[LeadResponse])
def list_leads(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    status_filter: Annotated[LeadStatus | None, Query(alias="status")] = None,
    search: str | None = None,
    owner_id: int | None = None,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    query = db.query(Lead).filter(Lead.is_archived.is_(False))
    query = apply_owner_scope(query, Lead.owner_id, db, current_user)
    if status_filter:
        query = query.filter(Lead.status == status_filter)
    if owner_id is not None:
        query = query.filter(Lead.owner_id == owner_id)
    if search:
        term = f"%{search.strip()}%"
        query = query.filter((Lead.first_name.ilike(term)) | (Lead.last_name.ilike(term)) | (Lead.email.ilike(term)))
    leads = query.order_by(Lead.created_at.desc()).offset(offset).limit(limit).all()
    # Resolve owner names in one query instead of per-row lazy loads.
    owner_ids = {lead.owner_id for lead in leads if lead.owner_id is not None}
    names = (
        {user.id: user.full_name for user in db.query(User).filter(User.id.in_(owner_ids)).all()}
        if owner_ids
        else {}
    )
    for lead in leads:
        lead.owner_name = names.get(lead.owner_id)
    return leads


@router.post("", response_model=LeadResponse, status_code=status.HTTP_201_CREATED)
def create_lead(
    payload: LeadCreate,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles(*WRITE_ROLES))],
    request: Request,
):
    values = payload.model_dump()
    owner_id = resolve_owner_or_error(db, current_user, values.pop("owner_id", None))
    lead = Lead(**values, owner_id=owner_id)
    db.add(lead)
    db.flush()
    if owner_id != current_user.id:
        record_audit(
            db,
            action="record.assigned",
            entity_type="lead",
            entity_id=lead.id,
            actor=current_user,
            details={"owner_id": owner_id},
            ip_address=client_ip(request),
        )
    notify_client_created(db, lead, current_user)
    db.commit()
    db.refresh(lead)
    return lead


@router.get("/export")
def export_leads(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    status_filter: Annotated[LeadStatus | None, Query(alias="status")] = None,
    search: str | None = None,
    owner_id: int | None = None,
):
    """Download the caller's visible leads as CSV and audit the export.

    Uses the same owner scoping and filters as the list endpoint, so an export
    can never contain rows the caller cannot already read.
    """

    allowed, retry_after, _ = limiter.check(
        f"export:{current_user.id}", EXPORT_LIMIT_PER_MINUTE, 60
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many exports. Try again in a minute.",
            headers={"Retry-After": str(max(1, math.ceil(retry_after)))},
        )

    query = db.query(Lead).filter(Lead.is_archived.is_(False))
    query = apply_owner_scope(query, Lead.owner_id, db, current_user)
    if status_filter:
        query = query.filter(Lead.status == status_filter)
    if owner_id is not None:
        query = query.filter(Lead.owner_id == owner_id)
    if search:
        term = f"%{search.strip()}%"
        query = query.filter(
            (Lead.first_name.ilike(term)) | (Lead.last_name.ilike(term)) | (Lead.email.ilike(term))
        )
    rows = query.order_by(Lead.created_at.desc()).limit(EXPORT_MAX_ROWS + 1).all()
    truncated = len(rows) > EXPORT_MAX_ROWS
    leads = rows[:EXPORT_MAX_ROWS]

    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(["First name", "Last name", "Email", "Phone", "Source", "Status", "Created"])
    for lead in leads:
        writer.writerow([
            lead.first_name,
            lead.last_name,
            lead.email or "",
            lead.phone or "",
            lead.source or "",
            lead.status,
            lead.created_at.isoformat() if lead.created_at else "",
        ])

    record_audit(
        db,
        action="data.exported",
        entity_type="lead",
        actor=current_user,
        details={
            "dataset": "leads",
            "format": "csv",
            "rows": len(leads),
            "truncated": truncated,
            "filters": {
                "status": status_filter.value if status_filter else None,
                "search": search[:120] if search else None,
                "owner_id": owner_id,
            },
        },
        ip_address=client_ip(request),
    )
    db.commit()

    filename = f"clarity-leads-{datetime.utcnow():%Y-%m-%d}.csv"
    return Response(
        content="\ufeff" + buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Export-Rows": str(len(leads)),
            "X-Export-Truncated": "true" if truncated else "false",
        },
    )


@router.get("/{lead_id}", response_model=LeadResponse)
def get_lead(
    lead_id: int,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    lead = get_lead_for_user(lead_id, db, current_user)
    if lead.owner_id is not None:
        owner = db.get(User, lead.owner_id)
        lead.owner_name = owner.full_name if owner else None
    return lead


@router.get("/{lead_id}/duplicates", response_model=DuplicateLeadList)
def get_lead_duplicates(
    lead_id: int,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    lead = get_lead_for_user(lead_id, db, current_user)
    return DuplicateLeadList(
        items=find_duplicate_leads(db, lead, current_user),
        checked_lead_id=lead.id,
    )


@router.post("/{lead_id}/merge", response_model=LeadMergeResponse)
def merge_lead(
    lead_id: int,
    payload: LeadMergeRequest,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles(*WRITE_ROLES))],
    request: Request,
):
    lead = get_lead_for_user(lead_id, db, current_user)
    duplicate_ids = list(dict.fromkeys(payload.duplicate_ids))
    if lead.id in duplicate_ids:
        raise HTTPException(status_code=422, detail="A lead cannot be merged into itself")
    duplicates = [get_lead_for_user(duplicate_id, db, current_user) for duplicate_id in duplicate_ids]
    if not duplicates:
        raise HTTPException(status_code=422, detail="Choose at least one duplicate lead")

    moved_activity_count, archived_count = merge_leads(db, lead, duplicates)
    record_audit(
        db,
        action="lead.merged",
        entity_type="lead",
        entity_id=lead.id,
        actor=current_user,
        details={
            "merged_ids": [duplicate.id for duplicate in duplicates],
            "moved_activity_count": moved_activity_count,
        },
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(lead)
    return LeadMergeResponse(
        target=lead,
        merged_ids=[duplicate.id for duplicate in duplicates],
        moved_activity_count=moved_activity_count,
        archived_count=archived_count,
    )


@router.post("/{lead_id}/convert", response_model=LeadConvertResponse, status_code=status.HTTP_201_CREATED)
def convert_lead(
    lead_id: int,
    payload: LeadConvertRequest,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles(*WRITE_ROLES))],
    request: Request,
):
    """Turn a qualified lead into a solution opportunity in one step."""

    lead = get_lead_for_user(lead_id, db, current_user)
    if lead.status == LeadStatus.CONVERTED:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This lead is already converted")

    values = payload.model_dump()
    requested_owner = values.pop("owner_id", None) or lead.owner_id
    owner_id = resolve_owner_or_error(db, current_user, requested_owner)
    opportunity_name = values.pop("name", None) or f"{lead.first_name} {lead.last_name} opportunity"
    opportunity = Opportunity(
        name=opportunity_name,
        source=lead.source,
        company_id=lead.company_id,
        owner_id=owner_id,
        **values,
    )
    db.add(opportunity)
    lead.status = LeadStatus.CONVERTED
    db.flush()
    record_audit(
        db,
        action="record.converted",
        entity_type="lead",
        entity_id=lead.id,
        actor=current_user,
        details={"opportunity_id": opportunity.id, "owner_id": owner_id},
        ip_address=client_ip(request),
    )

    owner = db.get(User, owner_id)
    recipients = {owner_id}
    if owner:
        recipients |= manager_ids(db, owner)
    notify(
        db,
        recipients,
        event="lead.converted",
        title=f"Lead converted: {lead.first_name} {lead.last_name}",
        body=f"Created opportunity: {opportunity.name}",
        kind="lead",
        entity_type="lead",
        entity_id=lead.id,
        link=f"/pipeline?deal={opportunity.id}",
        dedupe_hours=1,
    )
    db.commit()
    db.refresh(lead)
    db.refresh(opportunity)
    return LeadConvertResponse(lead=lead, opportunity=opportunity)


@router.patch("/{lead_id}", response_model=LeadResponse)
def update_lead(
    lead_id: int,
    payload: LeadUpdate,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles(*WRITE_ROLES))],
    request: Request,
):
    lead = get_lead_for_user(lead_id, db, current_user)
    values = payload.model_dump(exclude_unset=True)
    status_reason = values.pop("status_reason", None)
    previous_status = lead.status
    if "owner_id" in values:
        new_owner = resolve_owner_or_error(db, current_user, values.pop("owner_id"))
        if new_owner != lead.owner_id:
            previous_owner = lead.owner_id
            record_audit(
                db,
                action="record.reassigned",
                entity_type="lead",
                entity_id=lead.id,
                actor=current_user,
                details={"from": previous_owner, "to": new_owner},
                ip_address=client_ip(request),
            )
            lead.owner_id = new_owner
            owner = db.get(User, new_owner)
            if owner:
                notify_assignment(db, "lead", lead.id, owner, previous_owner)
    new_status = values.get("status", lead.status)
    reversal = is_status_reversal(previous_status, new_status)
    if reversal and not (status_reason or "").strip():
        raise HTTPException(status_code=422, detail="A reason is required when reversing a lead status")

    for field, value in values.items():
        setattr(lead, field, value)

    if reversal:
        owner = db.get(User, lead.owner_id) if lead.owner_id else current_user
        record_audit(
            db,
            action="lead.status_reversed",
            entity_type="lead",
            entity_id=lead.id,
            actor=current_user,
            details={
                "from": previous_status.value,
                "to": new_status.value,
                "reason": status_reason.strip(),
                "actor_employee_id": current_user.employee_id,
            },
            ip_address=client_ip(request),
        )
        notify(
            db,
            manager_ids(db, owner),
            event="lead.status_reversed",
            title=f"Status reversed: {lead.first_name} {lead.last_name}",
            body=f"{previous_status.value} → {new_status.value} by {current_user.full_name}. Reason: {status_reason.strip()}",
            kind="lead",
            entity_type="lead",
            entity_id=lead.id,
            link=f"/leads/{lead.id}",
            severity="warning",
            dedupe_hours=1,
        )

    if lead.status == LeadStatus.CONVERTED and previous_status != LeadStatus.CONVERTED:
        recipients = {lead.owner_id} if lead.owner_id else set()
        owner = db.get(User, lead.owner_id) if lead.owner_id else None
        if owner:
            recipients |= manager_ids(db, owner)
        notify(
            db,
            recipients,
            event="lead.converted",
            title=f"Lead converted: {lead.first_name} {lead.last_name}",
            kind="lead",
            entity_type="lead",
            entity_id=lead.id,
            link=f"/leads/{lead.id}",
            dedupe_hours=1,
        )
    elif lead.owner_id and lead.owner_id != current_user.id and values:
        notify(
            db,
            [lead.owner_id],
            event="lead.updated",
            title=f"Lead updated: {lead.first_name} {lead.last_name}",
            body=f"Updated by {current_user.full_name}.",
            kind="lead",
            entity_type="lead",
            entity_id=lead.id,
            link=f"/leads/{lead.id}",
            dedupe_hours=1,
        )
    db.commit()
    db.refresh(lead)
    return lead


@router.delete("/{lead_id}", status_code=status.HTTP_204_NO_CONTENT)
def archive_lead(
    lead_id: int,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles(*WRITE_ROLES))],
):
    lead = get_lead_for_user(lead_id, db, current_user)
    lead.is_archived = True
    db.commit()
