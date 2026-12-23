import json
import math
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core.access import ScopeUser, can_manage_team_data, visible_owner_ids
from app.core.audit import client_ip, record_audit
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.rate_limit import limiter
from app.models.report import Report
from app.models.user import User, UserRole
from app.schemas.report import ReportListItem, ReportResponse
from app.services.oversight import resolve_analytics_scope
from app.services.reports import build_report_payload, report_csv, report_title

router = APIRouter(prefix="/reports")

# Bulk reads are throttled per user and capped like the leads export.
EXPORT_LIMIT_PER_MINUTE = 6


def scoped_reports(db: Session, user: User):
    query = db.query(Report)
    owners = visible_owner_ids(db, user)
    if owners is not None:
        query = query.filter(Report.created_by_id.in_(owners))
    return query


def creator_names(db: Session, reports: list[Report]) -> dict[int, str]:
    ids = {report.created_by_id for report in reports}
    if not ids:
        return {}
    return {row[0]: row[1] for row in db.query(User.id, User.full_name).filter(User.id.in_(ids)).all()}


def serialize(report: Report, names: dict[int, str]) -> ReportResponse:
    return ReportResponse(
        id=report.id,
        period=report.period,
        period_start=report.period_start,
        period_end=report.period_end,
        title=report.title,
        created_by_id=report.created_by_id,
        created_by_name=names.get(report.created_by_id),
        created_at=report.created_at,
        payload=json.loads(report.payload),
    )


@router.get("", response_model=list[ReportListItem])
def list_reports(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    period: str | None = Query(default=None, pattern="^(weekly|monthly|quarterly)$"),
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    query = scoped_reports(db, current_user)
    if period:
        query = query.filter(Report.period == period)
    reports = query.order_by(Report.created_at.desc()).offset(offset).limit(limit).all()
    names = creator_names(db, reports)
    return [
        ReportListItem(
            id=report.id,
            period=report.period,
            period_start=report.period_start,
            period_end=report.period_end,
            title=report.title,
            created_by_id=report.created_by_id,
            created_by_name=names.get(report.created_by_id),
            created_at=report.created_at,
        )
        for report in reports
    ]


@router.post("/generate", response_model=ReportResponse, status_code=status.HTTP_201_CREATED)
def generate_report(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    request: Request = None,
    period: Annotated[str, Query(pattern="^(weekly|monthly|quarterly)$")] = "weekly",
    team_id: Annotated[int | None, Query(ge=1)] = None,
    manager_id: Annotated[int | None, Query(ge=1)] = None,
    agent_id: Annotated[int | None, Query(ge=1)] = None,
):
    report_user: User = current_user
    filters: dict[str, int | str | None] | None = None
    if any(value is not None for value in (team_id, manager_id, agent_id)):
        if current_user.role not in UserRole.DIRECTOR_ROLES:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only the Sales Director can generate team or individual filtered reports",
            )
        owner_ids, meta = resolve_analytics_scope(
            db,
            current_user,
            team_id=team_id,
            manager_id=manager_id,
            agent_id=agent_id,
        )
        report_user = ScopeUser(current_user, owner_ids, label=meta.get("scope_label"))
        filters = {
            key: meta.get(key)
            for key in ("team_id", "team_name", "manager_id", "manager_name", "agent_id", "individual_name")
            if meta.get(key) is not None
        }
    payload = build_report_payload(db, report_user, period)
    if filters:
        payload["scope"]["filters"] = filters
        payload["scope"]["filtered_owner_count"] = len(report_user._scope_owner_ids)
    start = datetime.fromisoformat(payload["period_start"])
    end = datetime.fromisoformat(payload["period_end"])
    title = report_title(period, start, end)
    scope_label = getattr(report_user, "_scope_label", None)
    if scope_label:
        title = f"{title} · {scope_label}"
    report = Report(
        period=period,
        period_start=start,
        period_end=end,
        title=title,
        payload=json.dumps(payload, default=str),
        created_by_id=current_user.id,
    )
    db.add(report)
    db.flush()
    record_audit(
        db,
        action="report.generated",
        entity_type="report",
        entity_id=report.id,
        actor=current_user,
        details={
            "period": period,
            "title": title,
            "filters": filters or {},
        },
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(report)
    return serialize(report, {current_user.id: current_user.full_name})


@router.get("/{report_id}", response_model=ReportResponse)
def read_report(
    report_id: int,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    report = scoped_reports(db, current_user).filter(Report.id == report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    return serialize(report, creator_names(db, [report]))


@router.get("/{report_id}/csv")
def download_report_csv(
    report_id: int,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    report = scoped_reports(db, current_user).filter(Report.id == report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")

    allowed, retry_after, _ = limiter.check(f"export:{current_user.id}", EXPORT_LIMIT_PER_MINUTE, 60)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many exports. Try again in a minute.",
            headers={"Retry-After": str(max(1, math.ceil(retry_after)))},
        )

    payload = json.loads(report.payload)
    csv_text = report_csv(payload)
    filename = f"{report.period}-report-{report.period_end:%Y%m%d}.csv"
    record_audit(
        db,
        action="report.exported",
        entity_type="report",
        entity_id=report.id,
        actor=current_user,
        details={
            "format": "csv",
            "period": report.period,
            "period_start": payload.get("period_start"),
            "period_end": payload.get("period_end"),
            "rows": max(0, len(csv_text.splitlines()) - 1),
        },
        ip_address=client_ip(request),
    )
    db.commit()
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Export-Rows": str(max(0, len(csv_text.splitlines()) - 1)),
        },
    )


@router.delete("/{report_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_report(
    report_id: int,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    report = scoped_reports(db, current_user).filter(Report.id == report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    if report.created_by_id != current_user.id and not can_manage_team_data(current_user):
        raise HTTPException(status_code=403, detail="You cannot delete this report")
    db.delete(report)
    db.commit()
