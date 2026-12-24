from datetime import datetime, timedelta, timezone
import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, or_, text
from sqlalchemy.orm import Session

from app.core.access import team_member_ids
from app.core.audit import client_ip, record_audit
from app.core.config import get_settings
from app.core.database import engine, get_db
from app.core.dependencies import require_roles
from app.core.security import generate_secure_token, hash_password, hash_token
from app.models.activity import Activity
from app.models.audit import AuditLog
from app.models.chat import Message
from app.models.company import Company
from app.models.contact import Contact
from app.models.invite import UserInvite
from app.models.lead import Lead
from app.models.notification import Notification
from app.models.opportunity import Opportunity
from app.models.report import Report
from app.models.session import UserSession
from app.models.team import Team, UserTeam
from app.models.territory import Territory
from app.models.user import User, UserRole
from app.schemas.admin import (
    AdminSessionResponse,
    AdminUserCreate,
    AdminUserResponse,
    AdminUserUpdate,
    AssignmentRequest,
    AuditLogResponse,
    EmailTemplatePreviewRequest,
    EmailTemplatePreviewResponse,
    EmailTemplateResponse,
    EmailTemplateTestRequest,
    EmailTemplateTestResponse,
    EmailTemplateUpdate,
    InviteCreate,
    InviteCreatedResponse,
    InviteResponse,
    OrganizationSummary,
    PasswordResetRequest,
    SecuritySummary,
    SystemHealth,
    TeamCreate,
    TeamResponse,
    TeamUpdate,
    TerritoryCreate,
    TerritoryResponse,
    TerritoryUpdate,
    UserSessionResponse,
)
from app.services.email_templates import (
    TemplateNotFoundError,
    TemplateValidationError,
    get_template_view,
    list_template_views,
    preview_template,
    reset_template,
    save_template,
)
from app.services.employee_ids import ensure_employee_id, generate_employee_id, validate_employee_id
from app.services.mailer import send_email, send_invite_email, send_welcome_email
from app.services.notifications import notify_assignment

router = APIRouter(prefix="/admin")
it_admin = Depends(require_roles(*UserRole.USER_ADMIN_ROLES))
STARTED_AT = datetime.utcnow()
APP_VERSION = "0.3.0"


def validate_role(role: str) -> None:
    if role not in UserRole.ALL:
        raise HTTPException(status_code=422, detail="Invalid role")


def validate_assignments(
    team_id: int | None,
    manager_id: int | None,
    territory_id: int | None,
    db: Session,
    user_id: int | None = None,
) -> None:
    if team_id is not None and not db.get(Team, team_id):
        raise HTTPException(status_code=404, detail="Team not found")
    if territory_id is not None and not db.get(Territory, territory_id):
        raise HTTPException(status_code=404, detail="Territory not found")
    if manager_id is not None:
        manager = db.get(User, manager_id)
        if not manager or not manager.is_active:
            raise HTTPException(status_code=404, detail="Active manager not found")
        if manager.role not in UserRole.MANAGER_ROLES:
            raise HTTPException(status_code=422, detail="A manager must have a Manager role")
        if manager_id == user_id:
            raise HTTPException(status_code=422, detail="A user cannot be their own manager")


def sync_team_membership(db: Session, user: User) -> None:
    memberships = db.query(UserTeam).filter(UserTeam.user_id == user.id).all()
    matched = False
    for membership in memberships:
        if user.team_id is not None and membership.team_id == user.team_id:
            membership.is_primary = True
            matched = True
        else:
            db.delete(membership)
    if user.team_id is not None and not matched:
        db.add(UserTeam(user_id=user.id, team_id=user.team_id, is_primary=True))


def revoke_user_sessions(db: Session, user_id: int) -> int:
    sessions = (
        db.query(UserSession)
        .filter(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .all()
    )
    for session in sessions:
        session.revoked_at = datetime.utcnow()
    return len(sessions)


@router.get("/users", response_model=list[AdminUserResponse])
def list_users(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, it_admin],
    search: str | None = None,
    role: str | None = None,
    team_id: int | None = None,
    active_only: bool = False,
    limit: int = Query(200, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    query = db.query(User)
    if active_only:
        query = query.filter(User.is_active.is_(True))
    if role:
        query = query.filter(User.role == role)
    if team_id is not None:
        query = query.filter(User.team_id == team_id)
    if search:
        term = f"%{search.strip()}%"
        query = query.filter(or_(User.full_name.ilike(term), User.email.ilike(term), User.employee_id.ilike(term)))
    return query.order_by(User.full_name).offset(offset).limit(limit).all()


@router.post("/users", response_model=AdminUserResponse, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: AdminUserCreate,
    db: Annotated[Session, Depends(get_db)],
    actor: Annotated[User, it_admin],
    request: Request,
):
    email = payload.email.strip().lower()
    validate_role(payload.role)
    validate_assignments(payload.team_id, payload.manager_id, payload.territory_id, db)
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="Email is already registered")
    if payload.employee_id:
        try:
            employee_id = validate_employee_id(payload.employee_id, payload.role)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        if db.query(User.id).filter(User.employee_id == employee_id).first():
            raise HTTPException(status_code=409, detail="Employee ID is already in use")
    else:
        employee_id = generate_employee_id(db, payload.role)
    user = User(
        email=email,
        full_name=payload.full_name.strip(),
        hashed_password=hash_password(payload.password),
        role=payload.role,
        team_id=payload.team_id,
        manager_id=payload.manager_id,
        territory_id=payload.territory_id,
        job_title=payload.job_title,
        phone=payload.phone,
        employee_id=employee_id,
        hire_date=payload.hire_date,
    )
    db.add(user)
    db.flush()
    sync_team_membership(db, user)
    record_audit(
        db,
        action="user.created",
        entity_type="user",
        entity_id=user.id,
        actor=actor,
        details={"email": user.email, "role": user.role},
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(user)
    welcome = send_welcome_email(db, user, actor)
    record_audit(
        db,
        action="user.welcome_email",
        entity_type="user",
        entity_id=user.id,
        actor=actor,
        details={"email": user.email, "delivered": welcome.delivered, "detail": welcome.detail},
        ip_address=client_ip(request),
        success=welcome.delivered,
    )
    db.commit()
    return user


@router.patch("/users/{user_id}", response_model=AdminUserResponse)
def update_user(
    user_id: int,
    payload: AdminUserUpdate,
    db: Annotated[Session, Depends(get_db)],
    actor: Annotated[User, it_admin],
    request: Request,
):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    ensure_employee_id(db, user)
    values = payload.model_dump(exclude_unset=True)
    if "role" in values:
        validate_role(values["role"])
    validate_assignments(
        values.get("team_id", user.team_id),
        values.get("manager_id", user.manager_id),
        values.get("territory_id", user.territory_id),
        db,
        user.id,
    )
    changes: dict[str, dict] = {}
    for field, value in values.items():
        previous = getattr(user, field)
        if field == "full_name" and isinstance(value, str):
            value = value.strip()
        if previous != value:
            changes[field] = {"from": str(previous), "to": str(value)}
            setattr(user, field, value)
    if "team_id" in values:
        sync_team_membership(db, user)
    if values.get("is_active") is True:
        user.failed_login_attempts = 0
        user.locked_until = None
    if values.get("is_active") is False:
        revoke_user_sessions(db, user.id)
    record_audit(
        db,
        action="user.updated",
        entity_type="user",
        entity_id=user.id,
        actor=actor,
        details={"changes": changes},
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(user)
    return user


@router.post("/users/{user_id}/reset-password", status_code=status.HTTP_204_NO_CONTENT)
def reset_user_password(
    user_id: int,
    payload: PasswordResetRequest,
    db: Annotated[Session, Depends(get_db)],
    actor: Annotated[User, it_admin],
    request: Request,
):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user.hashed_password = hash_password(payload.new_password)
    user.failed_login_attempts = 0
    user.locked_until = None
    revoked = revoke_user_sessions(db, user.id)
    record_audit(
        db,
        action="user.password_reset",
        entity_type="user",
        entity_id=user.id,
        actor=actor,
        details={"revoked_sessions": revoked},
        ip_address=client_ip(request),
    )
    db.commit()


@router.get("/users/{user_id}/sessions", response_model=list[UserSessionResponse])
def list_user_sessions(
    user_id: int,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, it_admin],
):
    return (
        db.query(UserSession)
        .filter(UserSession.user_id == user_id)
        .order_by(UserSession.created_at.desc())
        .all()
    )


@router.post("/users/{user_id}/unlock", response_model=AdminUserResponse)
def unlock_user(
    user_id: int,
    db: Annotated[Session, Depends(get_db)],
    actor: Annotated[User, it_admin],
    request: Request,
):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user.failed_login_attempts = 0
    user.locked_until = None
    record_audit(
        db,
        action="user.unlocked",
        entity_type="user",
        entity_id=user.id,
        actor=actor,
        details={"email": user.email},
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(user)
    return user


@router.post("/users/{user_id}/revoke-sessions")
def revoke_all_user_sessions(
    user_id: int,
    db: Annotated[Session, Depends(get_db)],
    actor: Annotated[User, it_admin],
    request: Request,
):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    revoked = revoke_user_sessions(db, user.id)
    record_audit(
        db,
        action="user.sessions_revoked",
        entity_type="user",
        entity_id=user.id,
        actor=actor,
        details={"revoked": revoked},
        ip_address=client_ip(request),
    )
    db.commit()
    return {"revoked": revoked}


@router.get("/sessions", response_model=list[AdminSessionResponse])
def list_active_sessions(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, it_admin],
    active_only: bool = True,
    limit: int = Query(200, ge=1, le=500),
):
    now = datetime.utcnow()
    query = db.query(UserSession, User).join(User, User.id == UserSession.user_id)
    if active_only:
        query = query.filter(UserSession.revoked_at.is_(None), UserSession.expires_at > now)
    rows = query.order_by(UserSession.created_at.desc()).limit(limit).all()
    return [
        AdminSessionResponse(
            **UserSessionResponse.model_validate(session).model_dump(),
            user_name=user.full_name,
            user_email=user.email,
            employee_id=user.employee_id,
            role=user.role,
        )
        for session, user in rows
    ]


@router.post("/sessions/{session_id}/revoke", status_code=status.HTTP_204_NO_CONTENT)
def revoke_session(
    session_id: int,
    db: Annotated[Session, Depends(get_db)],
    actor: Annotated[User, it_admin],
    request: Request,
):
    session = db.get(UserSession, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    session.revoked_at = datetime.utcnow()
    record_audit(
        db,
        action="session.revoked",
        entity_type="session",
        entity_id=session.id,
        actor=actor,
        details={"user_id": session.user_id},
        ip_address=client_ip(request),
    )
    db.commit()


@router.get("/teams", response_model=list[TeamResponse])
def list_teams(db: Annotated[Session, Depends(get_db)], _: Annotated[User, it_admin]):
    return db.query(Team).order_by(Team.name).all()


@router.post("/teams", response_model=TeamResponse, status_code=status.HTTP_201_CREATED)
def create_team(
    payload: TeamCreate,
    db: Annotated[Session, Depends(get_db)],
    actor: Annotated[User, it_admin],
    request: Request,
):
    if db.query(Team).filter(Team.name == payload.name.strip()).first():
        raise HTTPException(status_code=409, detail="Team name already exists")
    if payload.manager_id and not db.get(User, payload.manager_id):
        raise HTTPException(status_code=404, detail="Manager not found")
    team = Team(
        name=payload.name.strip(),
        department=payload.department.strip() if payload.department else None,
        description=payload.description,
        manager_id=payload.manager_id,
    )
    db.add(team)
    db.flush()
    record_audit(
        db,
        action="team.created",
        entity_type="team",
        entity_id=team.id,
        actor=actor,
        details={"name": team.name},
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(team)
    return team


@router.patch("/teams/{team_id}", response_model=TeamResponse)
def update_team(
    team_id: int,
    payload: TeamUpdate,
    db: Annotated[Session, Depends(get_db)],
    actor: Annotated[User, it_admin],
    request: Request,
):
    team = db.get(Team, team_id)
    if not team:
        raise HTTPException(status_code=404, detail="Team not found")
    values = payload.model_dump(exclude_unset=True)
    if values.get("manager_id") and not db.get(User, values["manager_id"]):
        raise HTTPException(status_code=404, detail="Manager not found")
    for field, value in values.items():
        setattr(team, field, value.strip() if isinstance(value, str) else value)
    record_audit(
        db,
        action="team.updated",
        entity_type="team",
        entity_id=team.id,
        actor=actor,
        details={"changes": list(values.keys())},
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(team)
    return team


@router.get("/territories", response_model=list[TerritoryResponse])
def list_territories(db: Annotated[Session, Depends(get_db)], _: Annotated[User, it_admin]):
    return db.query(Territory).order_by(Territory.name).all()


@router.post("/territories", response_model=TerritoryResponse, status_code=status.HTTP_201_CREATED)
def create_territory(
    payload: TerritoryCreate,
    db: Annotated[Session, Depends(get_db)],
    actor: Annotated[User, it_admin],
    request: Request,
):
    if db.query(Territory).filter(Territory.name == payload.name.strip()).first():
        raise HTTPException(status_code=409, detail="Territory name already exists")
    territory = Territory(
        name=payload.name.strip(),
        region=payload.region.strip() if payload.region else None,
        description=payload.description,
    )
    db.add(territory)
    db.flush()
    record_audit(
        db,
        action="territory.created",
        entity_type="territory",
        entity_id=territory.id,
        actor=actor,
        details={"name": territory.name},
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(territory)
    return territory


@router.patch("/territories/{territory_id}", response_model=TerritoryResponse)
def update_territory(
    territory_id: int,
    payload: TerritoryUpdate,
    db: Annotated[Session, Depends(get_db)],
    actor: Annotated[User, it_admin],
    request: Request,
):
    territory = db.get(Territory, territory_id)
    if not territory:
        raise HTTPException(status_code=404, detail="Territory not found")
    values = payload.model_dump(exclude_unset=True)
    for field, value in values.items():
        setattr(territory, field, value.strip() if isinstance(value, str) else value)
    record_audit(
        db,
        action="territory.updated",
        entity_type="territory",
        entity_id=territory.id,
        actor=actor,
        details={"changes": list(values.keys())},
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(territory)
    return territory


def _deliver_invite_email(
    db: Session,
    invite: UserInvite,
    invite_url: str,
    actor: User,
    request: Request,
    *,
    resent: bool = False,
):
    delivery = send_invite_email(db, invite, invite_url, actor)
    if delivery.delivered:
        invite.email_sent_at = datetime.utcnow()
        invite.email_last_error = None
    else:
        invite.email_last_error = delivery.detail[:255]
    record_audit(
        db,
        action="invite.email_delivery",
        entity_type="invite",
        entity_id=invite.id,
        actor=actor,
        details={
            "email": invite.email,
            "delivered": delivery.delivered,
            "detail": delivery.detail,
            "resent": resent,
        },
        ip_address=client_ip(request),
        success=delivery.delivered,
    )
    db.commit()
    db.refresh(invite)
    return delivery


@router.get("/invites", response_model=list[InviteResponse])
def list_invites(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, it_admin],
    pending_only: bool = False,
):
    query = db.query(UserInvite)
    if pending_only:
        query = query.filter(
            UserInvite.accepted_at.is_(None),
            UserInvite.revoked_at.is_(None),
            UserInvite.expires_at > datetime.utcnow(),
        )
    return query.order_by(UserInvite.created_at.desc()).all()


@router.post("/invites", response_model=InviteCreatedResponse, status_code=status.HTTP_201_CREATED)
def create_invite(
    payload: InviteCreate,
    db: Annotated[Session, Depends(get_db)],
    actor: Annotated[User, it_admin],
    request: Request,
):
    settings = get_settings()
    email = payload.email.strip().lower()
    validate_role(payload.role)
    validate_assignments(payload.team_id, payload.manager_id, payload.territory_id, db)
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="Email is already registered")
    existing = (
        db.query(UserInvite)
        .filter(
            UserInvite.email == email,
            UserInvite.accepted_at.is_(None),
            UserInvite.revoked_at.is_(None),
            UserInvite.expires_at > datetime.utcnow(),
        )
        .first()
    )
    if existing:
        raise HTTPException(status_code=409, detail="An active invitation already exists for this email")
    raw_token = generate_secure_token()
    invite = UserInvite(
        email=email,
        full_name=payload.full_name.strip(),
        role=payload.role,
        team_id=payload.team_id,
        manager_id=payload.manager_id,
        territory_id=payload.territory_id,
        token_hash=hash_token(raw_token),
        expires_at=datetime.utcnow() + timedelta(hours=settings.invite_expire_hours),
        invited_by_id=actor.id,
    )
    db.add(invite)
    db.flush()
    record_audit(
        db,
        action="invite.created",
        entity_type="invite",
        entity_id=invite.id,
        actor=actor,
        details={"email": email, "role": payload.role},
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(invite)
    invite_url = f"{settings.frontend_url}/accept-invite?token={raw_token}"
    delivery = _deliver_invite_email(db, invite, invite_url, actor, request)
    return InviteCreatedResponse(
        **InviteResponse.model_validate(invite).model_dump(),
        token=raw_token,
        invite_url=invite_url,
        email_sent=delivery.delivered,
        email_detail=delivery.detail,
    )


@router.post("/invites/{invite_id}/resend", response_model=InviteCreatedResponse)
def resend_invite(
    invite_id: int,
    db: Annotated[Session, Depends(get_db)],
    actor: Annotated[User, it_admin],
    request: Request,
):
    """Rotate the token and resend a pending invitation.

    Invitations store only a hash of the token, so a resend must issue a new
    one-time link. The previous link stops working immediately.
    """

    settings = get_settings()
    invite = db.get(UserInvite, invite_id)
    if not invite:
        raise HTTPException(status_code=404, detail="Invitation not found")
    if invite.accepted_at is not None:
        raise HTTPException(status_code=409, detail="Invitation has already been accepted")
    if invite.revoked_at is not None:
        raise HTTPException(status_code=409, detail="Invitation has been revoked")
    if invite.expires_at <= datetime.utcnow():
        raise HTTPException(status_code=409, detail="Invitation has expired. Create a new invitation instead.")
    if db.query(User).filter(User.email == invite.email).first():
        raise HTTPException(status_code=409, detail="Email is already registered")

    raw_token = generate_secure_token()
    invite.token_hash = hash_token(raw_token)
    invite.expires_at = datetime.utcnow() + timedelta(hours=settings.invite_expire_hours)
    invite.email_sent_at = None
    invite.email_last_error = None
    record_audit(
        db,
        action="invite.resent",
        entity_type="invite",
        entity_id=invite.id,
        actor=actor,
        details={"email": invite.email, "role": invite.role},
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(invite)
    invite_url = f"{settings.frontend_url}/accept-invite?token={raw_token}"
    delivery = _deliver_invite_email(db, invite, invite_url, actor, request, resent=True)
    return InviteCreatedResponse(
        **InviteResponse.model_validate(invite).model_dump(),
        token=raw_token,
        invite_url=invite_url,
        email_sent=delivery.delivered,
        email_detail=delivery.detail,
    )


@router.delete("/invites/{invite_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_invite(
    invite_id: int,
    db: Annotated[Session, Depends(get_db)],
    actor: Annotated[User, it_admin],
    request: Request,
):
    invite = db.get(UserInvite, invite_id)
    if not invite:
        raise HTTPException(status_code=404, detail="Invitation not found")
    invite.revoked_at = datetime.utcnow()
    record_audit(
        db,
        action="invite.revoked",
        entity_type="invite",
        entity_id=invite.id,
        actor=actor,
        details={"email": invite.email},
        ip_address=client_ip(request),
    )
    db.commit()


def _naive_utc(value: datetime | None) -> datetime | None:
    """Normalise a query timestamp to the naive UTC form stored in the DB."""

    if value is None:
        return None
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


@router.get("/audit-logs", response_model=list[AuditLogResponse])
def list_audit_logs(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, it_admin],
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
    start = _naive_utc(start_at)
    end = _naive_utc(end_at)
    if start and end and start > end:
        raise HTTPException(status_code=422, detail="start_at must be before end_at")

    query = db.query(AuditLog)
    if action:
        query = query.filter(AuditLog.action == action)
    if entity_type:
        query = query.filter(AuditLog.entity_type == entity_type)
    if actor_id is not None:
        query = query.filter(AuditLog.actor_id == actor_id)
    if request_id:
        query = query.filter(AuditLog.request_id == request_id.strip())
    if employee_id:
        query = query.filter(AuditLog.actor.has(employee_id=employee_id.strip().upper()))
    if success is not None:
        query = query.filter(AuditLog.success.is_(success))
    if start:
        query = query.filter(AuditLog.created_at >= start)
    if end:
        query = query.filter(AuditLog.created_at <= end)
    return query.order_by(AuditLog.created_at.desc()).offset(offset).limit(limit).all()


ENTITY_MODELS = {
    "lead": Lead,
    "contact": Contact,
    "opportunity": Opportunity,
    "activity": Activity,
}


@router.post("/assignments")
def assign_record(
    payload: AssignmentRequest,
    db: Annotated[Session, Depends(get_db)],
    actor: Annotated[User, Depends(require_roles(*UserRole.SALES_OVERSIGHT_ROLES))],
    request: Request,
):
    model = ENTITY_MODELS.get(payload.entity_type)
    if not model:
        raise HTTPException(status_code=422, detail="Unsupported entity type")
    record = db.get(model, payload.entity_id)
    visible = team_member_ids(db, actor)
    if not record or record.owner_id not in visible:
        raise HTTPException(status_code=404, detail="Record not found")
    owner = db.get(User, payload.owner_id)
    if (
        not owner
        or not owner.is_active
        or owner.role not in UserRole.BUSINESS_ROLES
        or owner.id not in visible
    ):
        raise HTTPException(status_code=404, detail="Active owner not found")
    previous_owner = record.owner_id
    record.owner_id = owner.id
    record_audit(
        db,
        action="record.reassigned",
        entity_type=payload.entity_type,
        entity_id=record.id,
        actor=actor,
        details={"from": previous_owner, "to": owner.id, "owner_name": owner.full_name},
        ip_address=client_ip(request),
    )
    notify_assignment(db, payload.entity_type, record.id, owner, previous_owner)
    db.commit()
    return {"entity_type": payload.entity_type, "entity_id": record.id, "owner_id": owner.id}


@router.get("/security/summary", response_model=SecuritySummary)
def security_summary(db: Annotated[Session, Depends(get_db)], _: Annotated[User, it_admin]):
    now = datetime.utcnow()
    since = now - timedelta(days=7)
    day_ago = now - timedelta(hours=24)
    stale_cutoff = now - timedelta(days=30)
    fresh_cutoff = now - timedelta(days=7)
    locked_accounts = (
        db.query(func.count(User.id)).filter(User.locked_until.is_not(None), User.locked_until > now).scalar() or 0
    )
    stale_accounts = (
        db.query(func.count(User.id))
        .filter(
            User.is_active.is_(True),
            or_(
                User.last_login_at < stale_cutoff,
                (User.last_login_at.is_(None)) & (User.created_at < fresh_cutoff),
            ),
        )
        .scalar()
        or 0
    )
    return SecuritySummary(
        active_users=db.query(func.count(User.id)).filter(User.is_active.is_(True)).scalar() or 0,
        deactivated_users=db.query(func.count(User.id)).filter(User.is_active.is_(False)).scalar() or 0,
        pending_invites=db.query(func.count(UserInvite.id))
        .filter(
            UserInvite.accepted_at.is_(None),
            UserInvite.revoked_at.is_(None),
            UserInvite.expires_at > now,
        )
        .scalar()
        or 0,
        active_sessions=db.query(func.count(UserSession.id))
        .filter(UserSession.revoked_at.is_(None), UserSession.expires_at > now)
        .scalar()
        or 0,
        failed_logins_7d=db.query(func.count(AuditLog.id))
        .filter(AuditLog.action == "auth.login", AuditLog.success.is_(False), AuditLog.created_at >= since)
        .scalar()
        or 0,
        successful_logins_7d=db.query(func.count(AuditLog.id))
        .filter(AuditLog.action == "auth.login", AuditLog.success.is_(True), AuditLog.created_at >= since)
        .scalar()
        or 0,
        failed_logins_24h=db.query(func.count(AuditLog.id))
        .filter(AuditLog.action == "auth.login", AuditLog.success.is_(False), AuditLog.created_at >= day_ago)
        .scalar()
        or 0,
        locked_accounts=locked_accounts,
        stale_accounts=stale_accounts,
        sessions_expiring_24h=db.query(func.count(UserSession.id))
        .filter(
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
            UserSession.expires_at <= now + timedelta(hours=24),
        )
        .scalar()
        or 0,
        recent_events=db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(10).all(),
    )


@router.get("/system/health", response_model=SystemHealth)
def system_health(db: Annotated[Session, Depends(get_db)], _: Annotated[User, it_admin]):
    settings = get_settings()
    now = datetime.utcnow()
    started = time.perf_counter()
    connected = True
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        connected = False
    latency_ms = round((time.perf_counter() - started) * 1000, 2)
    stale_cutoff = now - timedelta(days=30)
    fresh_cutoff = now - timedelta(days=7)
    counts = {
        "users": db.query(func.count(User.id)).scalar() or 0,
        "active_users": db.query(func.count(User.id)).filter(User.is_active.is_(True)).scalar() or 0,
        "managers": db.query(func.count(User.id)).filter(User.role.in_(UserRole.MANAGER_ROLES)).scalar() or 0,
        "agents": db.query(func.count(User.id)).filter(User.role == UserRole.SALES_REPRESENTATIVE).scalar() or 0,
        "teams": db.query(func.count(Team.id)).scalar() or 0,
        "territories": db.query(func.count(Territory.id)).scalar() or 0,
        "leads": db.query(func.count(Lead.id)).filter(Lead.is_archived.is_(False)).scalar() or 0,
        "contacts": db.query(func.count(Contact.id)).scalar() or 0,
        "companies": db.query(func.count(Company.id)).scalar() or 0,
        "opportunities": db.query(func.count(Opportunity.id)).scalar() or 0,
        "activities": db.query(func.count(Activity.id)).scalar() or 0,
        "notifications": db.query(func.count(Notification.id)).scalar() or 0,
        "chat_messages": db.query(func.count(Message.id)).scalar() or 0,
        "reports": db.query(func.count(Report.id)).scalar() or 0,
        "audit_logs": db.query(func.count(AuditLog.id)).scalar() or 0,
        "active_sessions": db.query(func.count(UserSession.id))
        .filter(UserSession.revoked_at.is_(None), UserSession.expires_at > now)
        .scalar()
        or 0,
        "pending_invites": db.query(func.count(UserInvite.id))
        .filter(UserInvite.accepted_at.is_(None), UserInvite.revoked_at.is_(None), UserInvite.expires_at > now)
        .scalar()
        or 0,
    }
    security = {
        "locked_accounts": db.query(func.count(User.id))
        .filter(User.locked_until.is_not(None), User.locked_until > now)
        .scalar()
        or 0,
        "stale_accounts": db.query(func.count(User.id))
        .filter(
            User.is_active.is_(True),
            or_(
                User.last_login_at < stale_cutoff,
                (User.last_login_at.is_(None)) & (User.created_at < fresh_cutoff),
            ),
        )
        .scalar()
        or 0,
        "sessions_expiring_24h": db.query(func.count(UserSession.id))
        .filter(
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
            UserSession.expires_at <= now + timedelta(hours=24),
        )
        .scalar()
        or 0,
        "failed_logins_24h": db.query(func.count(AuditLog.id))
        .filter(AuditLog.action == "auth.login", AuditLog.success.is_(False), AuditLog.created_at >= now - timedelta(hours=24))
        .scalar()
        or 0,
    }
    return SystemHealth(
        status="ok" if connected else "degraded",
        app_name=settings.app_name,
        version=APP_VERSION,
        environment=settings.environment,
        server_time=now,
        uptime_seconds=int((now - STARTED_AT).total_seconds()),
        database_connected=connected,
        database_latency_ms=latency_ms,
        database_dialect=engine.url.get_backend_name(),
        counts=counts,
        security=security,
        configuration={
            "ai_provider": settings.ai_provider or "none",
            "ai_model": settings.ai_model or "rules only",
            "email_provider": settings.email_provider_name or "not configured",
            "email_from": settings.workspace_from_email or "not configured",
            "email_from_name": settings.workspace_from_name,
            "audit_retention_days": str(max(365, settings.audit_log_retention_days)),
            "scheduler_enabled": settings.enable_scheduler,
            "public_registration": settings.allow_public_registration,
            "password_lockout_attempts": str(settings.max_failed_logins),
            "lockout_minutes": str(settings.lockout_minutes),
            "session_days": str(settings.refresh_token_expire_days),
        },
    )


@router.get("/organization/summary", response_model=OrganizationSummary)
def organization_summary(db: Annotated[Session, Depends(get_db)], _: Annotated[User, it_admin]):
    return OrganizationSummary(
        users=db.query(func.count(User.id)).scalar() or 0,
        teams=db.query(func.count(Team.id)).scalar() or 0,
        territories=db.query(func.count(Territory.id)).scalar() or 0,
        managers=db.query(func.count(User.id)).filter(User.role == UserRole.SALES_MANAGER).scalar() or 0,
        unassigned_users=db.query(func.count(User.id)).filter(User.team_id.is_(None)).scalar() or 0,
    )


def _template_error(error: Exception) -> HTTPException:
    if isinstance(error, TemplateNotFoundError):
        return HTTPException(status_code=404, detail=str(error))
    return HTTPException(status_code=422, detail=str(error))


@router.get("/email-templates", response_model=list[EmailTemplateResponse])
def list_email_templates(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, it_admin],
):
    return list_template_views(db)


@router.get("/email-templates/{template_key}", response_model=EmailTemplateResponse)
def get_email_template(
    template_key: str,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, it_admin],
):
    try:
        return get_template_view(db, template_key)
    except TemplateNotFoundError as error:
        raise _template_error(error) from error


@router.put("/email-templates/{template_key}", response_model=EmailTemplateResponse)
def update_email_template(
    template_key: str,
    payload: EmailTemplateUpdate,
    db: Annotated[Session, Depends(get_db)],
    actor: Annotated[User, it_admin],
    request: Request,
):
    try:
        existing = get_template_view(db, template_key)
        updated = save_template(db, template_key, payload.subject, payload.html_body, actor)
    except (TemplateNotFoundError, TemplateValidationError) as error:
        raise _template_error(error) from error
    changed_subject = existing["subject"] != updated["subject"]
    changed_body = existing["html_body"] != updated["html_body"]
    record_audit(
        db,
        action="email_template.updated",
        entity_type="email_template",
        actor=actor,
        details={
            "key": template_key,
            "subject": updated["subject"],
            "changed": [
                field
                for field, changed in (("subject", changed_subject), ("html_body", changed_body))
                if changed
            ],
        },
        ip_address=client_ip(request),
    )
    db.commit()
    return updated


@router.delete("/email-templates/{template_key}", response_model=EmailTemplateResponse)
def reset_email_template(
    template_key: str,
    db: Annotated[Session, Depends(get_db)],
    actor: Annotated[User, it_admin],
    request: Request,
):
    try:
        reset, existed = reset_template(db, template_key)
    except TemplateNotFoundError as error:
        raise _template_error(error) from error
    record_audit(
        db,
        action="email_template.reset",
        entity_type="email_template",
        actor=actor,
        details={"key": template_key, "was_customized": existed},
        ip_address=client_ip(request),
    )
    db.commit()
    return reset


@router.post("/email-templates/{template_key}/preview", response_model=EmailTemplatePreviewResponse)
def preview_email_template(
    template_key: str,
    payload: EmailTemplatePreviewRequest,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, it_admin],
):
    try:
        rendered = preview_template(
            db,
            template_key,
            payload.subject,
            payload.html_body,
        )
    except (TemplateNotFoundError, TemplateValidationError) as error:
        raise _template_error(error) from error
    return EmailTemplatePreviewResponse(
        subject=rendered.subject,
        html_body=rendered.html_body,
        text_body=rendered.text_body,
    )


@router.post("/email-templates/{template_key}/test", response_model=EmailTemplateTestResponse)
def send_test_email_template(
    template_key: str,
    payload: EmailTemplateTestRequest,
    db: Annotated[Session, Depends(get_db)],
    actor: Annotated[User, it_admin],
    request: Request,
):
    try:
        rendered = preview_template(
            db,
            template_key,
            payload.subject,
            payload.html_body,
        )
    except (TemplateNotFoundError, TemplateValidationError) as error:
        raise _template_error(error) from error
    recipient = payload.to or actor.email
    result = send_email(
        db,
        to=recipient,
        subject=rendered.subject,
        text=rendered.text_body,
        html_body=rendered.html_body,
        sender=actor,
    )
    record_audit(
        db,
        action="email_template.test_sent",
        entity_type="email_template",
        actor=actor,
        details={
            "key": template_key,
            "to": recipient,
            "delivered": result.delivered,
            "detail": result.detail,
        },
        ip_address=client_ip(request),
        success=result.delivered,
    )
    db.commit()
    return EmailTemplateTestResponse(
        delivered=result.delivered,
        detail=result.detail,
        to=recipient,
    )
