import json
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.core.access import can_manage_team_data, visible_owner_ids
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.report import Report
from app.models.user import User
from app.schemas.report import ReportListItem, ReportResponse
from app.services.reports import build_report_payload, report_csv, report_title

router = APIRouter(prefix="/reports")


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
    period: str = Query("weekly", pattern="^(weekly|monthly|quarterly)$"),
):
    payload = build_report_payload(db, current_user, period)
    report = Report(
        period=period,
        period_start=datetime.fromisoformat(payload["period_start"]),
        period_end=datetime.fromisoformat(payload["period_end"]),
        title=report_title(period, datetime.fromisoformat(payload["period_start"]), datetime.fromisoformat(payload["period_end"])),
        payload=json.dumps(payload, default=str),
        created_by_id=current_user.id,
    )
    db.add(report)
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
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    report = scoped_reports(db, current_user).filter(Report.id == report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    payload = json.loads(report.payload)
    filename = f"{report.period}-report-{report.period_end:%Y%m%d}.csv"
    return Response(
        content=report_csv(payload),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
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
