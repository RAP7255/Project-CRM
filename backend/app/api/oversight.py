"""Sales Director oversight endpoints.

Account administration, team management, password resets, and invitations stay
with the Superadmin. The Sales Director has company-wide customer data access
plus filtered reporting, centralized performance analytics, audit review, and
security oversight (active sessions, revocations, and authorization summary).
Private notes and encrypted chat content remain out of scope.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.core.audit import client_ip, record_audit
from app.core.database import get_db
from app.core.dependencies import require_roles
from app.models.session import UserSession
from app.models.user import User, UserRole
from app.schemas.admin import AdminSessionResponse, AuditLogResponse, SecuritySummary
from app.schemas.oversight import (
    AuthorizationOverview,
    CentralizedPerformance,
    OversightFilters,
)
from app.services.oversight import (
    admin_session_response,
    build_authorization_overview,
    build_centralized_performance,
    build_filters,
    build_security_summary,
    list_sessions,
    query_audit_logs,
)

router = APIRouter(prefix="/oversight")
director = Depends(require_roles(*UserRole.DIRECTOR_ROLES))


@router.get("/filters", response_model=OversightFilters)
def oversight_filters(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, director],
):
    return build_filters(db)


@router.get("/performance", response_model=CentralizedPerformance)
def oversight_performance(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, director],
    team_id: int | None = Query(default=None, ge=1),
    manager_id: int | None = Query(default=None, ge=1),
    agent_id: int | None = Query(default=None, ge=1),
):
    return build_centralized_performance(
        db,
        current_user,
        team_id=team_id,
        manager_id=manager_id,
        agent_id=agent_id,
    )


@router.get("/audit-logs", response_model=list[AuditLogResponse])
def oversight_audit_logs(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, director],
    action: str | None = None,
    entity_type: str | None = None,
    actor_id: int | None = None,
    request_id: str | None = None,
    employee_id: str | None = None,
    success: bool | None = None,
    start_at: Annotated[datetime | None, Query(description="Inclusive lower bound (ISO 8601)")] = None,
    end_at: Annotated[datetime | None, Query(description="Inclusive upper bound (ISO 8601)")] = None,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    return query_audit_logs(
        db,
        action=action,
        entity_type=entity_type,
        actor_id=actor_id,
        request_id=request_id,
        employee_id=employee_id,
        success=success,
        start_at=start_at,
        end_at=end_at,
        limit=limit,
        offset=offset,
    )


@router.get("/security/summary", response_model=SecuritySummary)
def oversight_security_summary(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, director],
):
    return build_security_summary(db)


@router.get("/sessions", response_model=list[AdminSessionResponse])
def oversight_sessions(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, director],
    active_only: bool = True,
    limit: int = Query(200, ge=1, le=500),
):
    return list_sessions(db, active_only=active_only, limit=limit)


@router.post("/sessions/{session_id}/revoke", status_code=status.HTTP_204_NO_CONTENT)
def oversight_revoke_session(
    session_id: int,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    actor: Annotated[User, director],
):
    session = db.get(UserSession, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    target = db.get(User, session.user_id)
    if target and target.role in UserRole.OVERSIGHT_ROLES and target.id != actor.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Sales Director cannot revoke sessions for Superadmin or another Sales Director account",
        )
    if session.revoked_at is None:
        session.revoked_at = datetime.utcnow()
    record_audit(
        db,
        action="oversight.session_revoked",
        entity_type="session",
        entity_id=session.id,
        actor=actor,
        details={"user_id": session.user_id},
        ip_address=client_ip(request),
    )
    db.commit()


@router.post("/users/{user_id}/revoke-sessions")
def oversight_revoke_user_sessions(
    user_id: int,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    actor: Annotated[User, director],
):
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    if target.id == actor.id:
        raise HTTPException(status_code=422, detail="Sign out from your account menu to end your own session")
    if target.role in UserRole.OVERSIGHT_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Sales Director cannot revoke sessions for Superadmin or another Sales Director account",
        )
    now = datetime.utcnow()
    sessions = (
        db.query(UserSession)
        .filter(UserSession.user_id == target.id, UserSession.revoked_at.is_(None))
        .all()
    )
    for session in sessions:
        session.revoked_at = now
    record_audit(
        db,
        action="oversight.user_sessions_revoked",
        entity_type="user",
        entity_id=target.id,
        actor=actor,
        details={"revoked": len(sessions), "email": target.email},
        ip_address=client_ip(request),
    )
    db.commit()
    return {"revoked": len(sessions)}


@router.get("/authorization", response_model=AuthorizationOverview)
def oversight_authorization(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, director],
):
    return build_authorization_overview(db)
