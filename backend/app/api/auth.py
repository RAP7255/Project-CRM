from datetime import datetime, timedelta
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.audit import client_ip, record_audit
from app.core.config import get_settings
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.security import (
    create_access_token,
    decode_access_token,
    generate_secure_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.models.invite import UserInvite
from app.models.mail_account import UserMailAccount
from app.models.password_reset import PasswordResetToken
from app.models.session import UserSession
from app.models.user import User, UserRole
from app.services.employee_ids import ensure_employee_id
from app.services.mailer import send_email, send_password_reset_email
from app.services.email_templates import render_email_template
from app.services.notifications import notify
from app.schemas.auth import (
    LoginRequest,
    PasswordChangeRequest,
    PasswordResetConfirm,
    PasswordResetRequest,
    PasswordResetRequestedResponse,
    PasswordResetValidate,
    PasswordResetValidateResponse,
    ProfileUpdate,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from app.schemas.admin import InviteAcceptRequest, UserSessionResponse
from app.schemas.mail import (
    InviteValidateRequest,
    InviteValidateResponse,
    MailAccountResponse,
    MailAccountUpsert,
    MailResultResponse,
)
from app.core.crypto import encrypt_secret

router = APIRouter(prefix="/auth")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")
logger = logging.getLogger(__name__)

# Verified against this dummy hash when the email is unknown so a failed login
# takes roughly the same time whether or not the account exists.
_DUMMY_PASSWORD_HASH = hash_password("clarity-timing-equalizer-not-a-real-password")


def create_user_session(db: Session, user: User, request: Request | None) -> tuple[UserSession, str]:
    settings = get_settings()
    refresh_token = generate_secure_token()
    session = UserSession(
        user_id=user.id,
        token_hash=hash_token(refresh_token),
        user_agent=(request.headers.get("user-agent") if request else None),
        ip_address=client_ip(request),
        expires_at=datetime.utcnow() + timedelta(days=settings.refresh_token_expire_days),
    )
    db.add(session)
    db.flush()
    return session, refresh_token


def token_response(user: User, session: UserSession, refresh_token: str) -> TokenResponse:
    settings = get_settings()
    refresh_expires = max(0, int((session.expires_at - datetime.utcnow()).total_seconds()))
    return TokenResponse(
        access_token=create_access_token(user.id, session_id=session.id),
        refresh_token=refresh_token,
        expires_in=settings.access_token_expire_minutes * 60,
        refresh_expires_in=refresh_expires,
        user=UserResponse.model_validate(user),
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register_user(payload: RegisterRequest, db: Annotated[Session, Depends(get_db)], request: Request):
    settings = get_settings()
    if not settings.allow_public_registration or settings.environment.lower() == "production":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Public registration is disabled. Ask your IT administrator for an invitation.",
        )
    email = payload.email.strip().lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email is already registered")

    user = User(
        email=email,
        full_name=payload.full_name.strip(),
        hashed_password=hash_password(payload.password),
        role=UserRole.SALES_REPRESENTATIVE,
    )
    db.add(user)
    db.flush()
    ensure_employee_id(db, user)
    session, refresh_token = create_user_session(db, user, request)
    record_audit(
        db,
        action="auth.registered",
        entity_type="user",
        entity_id=user.id,
        actor=user,
        details={"email": user.email},
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(user)
    return token_response(user, session, refresh_token)


def _resolve_invite(db: Session, raw_token: str) -> UserInvite:
    invite = (
        db.query(UserInvite)
        .filter(UserInvite.token_hash == hash_token(raw_token))
        .first()
    )
    if not invite:
        raise HTTPException(status_code=400, detail="Invitation link is invalid")
    if invite.revoked_at is not None:
        raise HTTPException(status_code=400, detail="Invitation has been revoked")
    if invite.accepted_at is not None:
        raise HTTPException(status_code=400, detail="Invitation has already been used")
    if invite.expires_at < datetime.utcnow():
        raise HTTPException(status_code=400, detail="Invitation has expired")
    return invite


@router.post("/invite/validate", response_model=InviteValidateResponse)
def validate_invite(payload: InviteValidateRequest, db: Annotated[Session, Depends(get_db)]):
    invite = _resolve_invite(db, payload.token)
    if db.query(User).filter(User.email == invite.email).first():
        raise HTTPException(status_code=409, detail="Email is already registered")
    return InviteValidateResponse(
        email=invite.email,
        full_name=invite.full_name,
        role=invite.role,
        role_label=UserRole.LABELS.get(invite.role, invite.role),
        expires_at=invite.expires_at,
    )


@router.post("/accept-invite", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def accept_invite(payload: InviteAcceptRequest, db: Annotated[Session, Depends(get_db)], request: Request):
    invite = _resolve_invite(db, payload.token)
    if db.query(User).filter(User.email == invite.email).first():
        raise HTTPException(status_code=409, detail="Email is already registered")

    user = User(
        email=invite.email,
        full_name=(payload.full_name or invite.full_name).strip(),
        hashed_password=hash_password(payload.password),
        role=invite.role,
        team_id=invite.team_id,
        manager_id=invite.manager_id,
        territory_id=invite.territory_id,
    )
    db.add(user)
    db.flush()
    ensure_employee_id(db, user)
    invite.accepted_at = datetime.utcnow()
    session, refresh_token = create_user_session(db, user, request)
    record_audit(
        db,
        action="invite.accepted",
        entity_type="user",
        entity_id=user.id,
        actor=user,
        details={"email": user.email, "role": user.role, "invite_id": invite.id},
        ip_address=client_ip(request),
    )
    if invite.invited_by_id:
        role_label = UserRole.LABELS.get(user.role, user.role)
        notify(
            db,
            [invite.invited_by_id],
            event="invite.accepted",
            title=f"{user.full_name} accepted your invitation",
            body=f"{user.email} activated their Clarity CRM account as {role_label}.",
            kind="system",
            entity_type="user",
            entity_id=user.id,
            link="/admin",
        )
    db.commit()
    db.refresh(user)
    return token_response(user, session, refresh_token)


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Annotated[Session, Depends(get_db)], request: Request):
    settings = get_settings()
    raw_identifier = payload.email.strip()
    email = raw_identifier.lower()
    user = db.query(User).filter(User.email == email).first()
    if user is None:
        # Staff can sign in with their full name as well as their work email.
        # Only an unambiguous exact name match is accepted, so duplicate names
        # never grant access to an arbitrary account.
        name_matches = (
            db.query(User)
            .filter(func.lower(func.trim(User.full_name)) == email)
            .limit(2)
            .all()
        )
        if len(name_matches) == 1:
            user = name_matches[0]
    now = datetime.utcnow()

    if user and user.locked_until and user.locked_until > now:
        record_audit(
            db,
            action="auth.login",
            entity_type="user",
            entity_id=user.id,
            actor=user,
            details={"email": email, "reason": "locked"},
            ip_address=client_ip(request),
            success=False,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail="Account is temporarily locked after repeated failed sign-in attempts.",
        )

    if user:
        password_ok = verify_password(payload.password, user.hashed_password)
    else:
        # Keep unknown-email logins as slow as real ones to avoid disclosing
        # which addresses have accounts through response timing.
        verify_password(payload.password, _DUMMY_PASSWORD_HASH)
        password_ok = False

    if not user or not password_ok:
        if user:
            user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
            if user.failed_login_attempts >= settings.max_failed_logins:
                user.locked_until = now + timedelta(minutes=settings.lockout_minutes)
                user.failed_login_attempts = 0
        record_audit(
            db,
            action="auth.login",
            entity_type="user",
            entity_id=user.id if user else None,
            actor=user,
            details={"email": email, "reason": "invalid_credentials"},
            ip_address=client_ip(request),
            success=False,
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")

    if not user.is_active:
        record_audit(
            db,
            action="auth.login",
            entity_type="user",
            entity_id=user.id,
            actor=user,
            details={"email": email, "reason": "inactive"},
            ip_address=client_ip(request),
            success=False,
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is inactive")

    user.failed_login_attempts = 0
    user.locked_until = None
    user.last_login_at = now
    session, refresh_token = create_user_session(db, user, request)
    record_audit(
        db,
        action="auth.login",
        entity_type="user",
        entity_id=user.id,
        actor=user,
        details={"email": email, "session_id": session.id},
        ip_address=client_ip(request),
        success=True,
    )
    db.commit()
    db.refresh(user)
    return token_response(user, session, refresh_token)


@router.post("/refresh", response_model=TokenResponse)
def refresh_session(payload: RefreshRequest, db: Annotated[Session, Depends(get_db)], request: Request):
    """Exchange a refresh token for a fresh access token.

    Rotation is intentional: the presented refresh token is revoked and a new
    one is issued alongside the new access token, so a stolen token can only be
    used once before the legitimate client's next refresh breaks the chain.
    """

    now = datetime.utcnow()
    session = (
        db.query(UserSession)
        .filter(UserSession.token_hash == hash_token(payload.refresh_token))
        .first()
    )
    if not session or session.revoked_at is not None or session.expires_at <= now:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session has expired. Please sign in again.")

    user = db.get(User, session.user_id)
    if not user or not user.is_active:
        session.revoked_at = now
        db.commit()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is inactive")

    session.revoked_at = now
    session.last_used_at = now
    rotated_session, new_refresh = create_user_session(db, user, request)
    record_audit(
        db,
        action="auth.token_refreshed",
        entity_type="user",
        entity_id=user.id,
        actor=user,
        details={"previous_session_id": session.id, "session_id": rotated_session.id},
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(user)
    return token_response(user, rotated_session, new_refresh)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(token: Annotated[str, Depends(oauth2_scheme)], db: Annotated[Session, Depends(get_db)]):
    try:
        payload = decode_access_token(token)
    except Exception:
        return
    session_id = payload.get("sid")
    if session_id is not None:
        session = db.get(UserSession, int(session_id))
        if session and session.revoked_at is None:
            session.revoked_at = datetime.utcnow()
            db.commit()


@router.get("/me", response_model=UserResponse)
def get_me(current_user: Annotated[User, Depends(get_current_user)]):
    return current_user


@router.patch("/me", response_model=UserResponse)
def update_me(
    payload: ProfileUpdate,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    request: Request,
):
    if current_user.role != UserRole.IT_ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Profile details are managed by your Superadmin. You may only change your password.",
        )
    values = payload.model_dump(exclude_unset=True)
    changes: dict[str, dict] = {}
    for field, value in values.items():
        if isinstance(value, str):
            value = value.strip()
            if field in {"phone", "job_title"} and not value:
                value = None
        previous = getattr(current_user, field)
        if previous != value:
            changes[field] = {"from": str(previous), "to": str(value)}
            setattr(current_user, field, value)
    if changes:
        record_audit(
            db,
            action="user.profile_updated",
            entity_type="user",
            entity_id=current_user.id,
            actor=current_user,
            details={"changes": changes},
            ip_address=client_ip(request),
        )
        db.commit()
        db.refresh(current_user)
    return current_user


@router.get("/mail-account", response_model=MailAccountResponse | None)
def get_mail_account(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    account = (
        db.query(UserMailAccount)
        .filter(UserMailAccount.user_id == current_user.id)
        .first()
    )
    return MailAccountResponse.from_model(account) if account else None


@router.put("/mail-account", response_model=MailAccountResponse)
def upsert_mail_account(
    payload: MailAccountUpsert,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    request: Request,
):
    account = (
        db.query(UserMailAccount)
        .filter(UserMailAccount.user_id == current_user.id)
        .first()
    )
    created = account is None
    if account is None:
        account = UserMailAccount(user_id=current_user.id)
        db.add(account)
    account.email_address = payload.email_address
    account.display_name = payload.display_name
    account.smtp_host = payload.smtp_host
    account.smtp_port = payload.smtp_port
    account.smtp_username = payload.smtp_username
    account.use_tls = payload.use_tls
    account.use_ssl = payload.use_ssl
    if payload.smtp_password:
        account.smtp_password_encrypted = encrypt_secret(payload.smtp_password)
    account.is_verified = False
    account.last_verified_at = None
    record_audit(
        db,
        action="mail_account.created" if created else "mail_account.updated",
        entity_type="user",
        entity_id=current_user.id,
        actor=current_user,
        details={
            "email_address": account.email_address,
            "smtp_host": account.smtp_host,
            "password_changed": bool(payload.smtp_password),
        },
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(account)
    return MailAccountResponse.from_model(account)


@router.delete("/mail-account", status_code=status.HTTP_204_NO_CONTENT)
def delete_mail_account(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    request: Request,
):
    account = (
        db.query(UserMailAccount)
        .filter(UserMailAccount.user_id == current_user.id)
        .first()
    )
    if not account:
        raise HTTPException(status_code=404, detail="No mail account is configured")
    db.delete(account)
    record_audit(
        db,
        action="mail_account.deleted",
        entity_type="user",
        entity_id=current_user.id,
        actor=current_user,
        details={"email_address": account.email_address},
        ip_address=client_ip(request),
    )
    db.commit()


@router.post("/mail-account/test", response_model=MailResultResponse)
def test_mail_account(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    request: Request,
):
    account = (
        db.query(UserMailAccount)
        .filter(UserMailAccount.user_id == current_user.id)
        .first()
    )
    if not account:
        raise HTTPException(status_code=404, detail="Add and save your mail account before testing it")
    rendered = render_email_template(
        db,
        "mail_test",
        {
            "user_name": current_user.full_name,
            "email": account.email_address,
            "sign_in_url": f"{get_settings().frontend_url.rstrip('/')}/login",
        },
    )
    result = send_email(
        db,
        to=account.email_address,
        subject=rendered.subject,
        text=rendered.text_body,
        html_body=rendered.html_body,
        sender=current_user,
    )
    if result.delivered:
        account.is_verified = True
        account.last_verified_at = datetime.utcnow()
        db.commit()
    record_audit(
        db,
        action="mail_account.tested",
        entity_type="user",
        entity_id=current_user.id,
        actor=current_user,
        details={"delivered": result.delivered},
        ip_address=client_ip(request),
        success=result.delivered,
    )
    return MailResultResponse(delivered=result.delivered, detail=result.detail)


@router.get("/onboarding")
def get_onboarding(current_user: Annotated[User, Depends(get_current_user)]):
    return {"completed": current_user.onboarding_completed_at is not None}


@router.patch("/onboarding")
def complete_onboarding(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    if current_user.onboarding_completed_at is None:
        current_user.onboarding_completed_at = datetime.utcnow()
        db.commit()
        db.refresh(current_user)
    return {"completed": True}


@router.get("/sessions", response_model=list[UserSessionResponse])
def my_sessions(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    return (
        db.query(UserSession)
        .filter(UserSession.user_id == current_user.id)
        .order_by(UserSession.created_at.desc())
        .all()
    )


@router.post("/sessions/revoke-others")
def revoke_other_sessions(
    token: Annotated[str, Depends(oauth2_scheme)],
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    request: Request,
):
    try:
        payload = decode_access_token(token)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid session") from None
    current_session_id = payload.get("sid")
    query = db.query(UserSession).filter(
        UserSession.user_id == current_user.id,
        UserSession.revoked_at.is_(None),
    )
    if current_session_id is not None:
        query = query.filter(UserSession.id != int(current_session_id))
    sessions = query.all()
    now = datetime.utcnow()
    for session in sessions:
        session.revoked_at = now
    record_audit(
        db,
        action="auth.sessions_revoked",
        entity_type="user",
        entity_id=current_user.id,
        actor=current_user,
        details={"revoked": len(sessions)},
        ip_address=client_ip(request),
    )
    db.commit()
    return {"revoked": len(sessions)}


@router.post("/sessions/{session_id}/revoke", status_code=status.HTTP_204_NO_CONTENT)
def revoke_my_session(
    session_id: int,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    session = db.get(UserSession, session_id)
    if not session or session.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Session not found")
    session.revoked_at = datetime.utcnow()
    db.commit()


def _resolve_reset_token(db: Session, raw_token: str) -> tuple[PasswordResetToken, User]:
    record = (
        db.query(PasswordResetToken)
        .filter(PasswordResetToken.token_hash == hash_token(raw_token))
        .first()
    )
    if not record or record.used_at is not None or record.expires_at <= datetime.utcnow():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This password reset link is invalid or has expired. Request a new one.",
        )
    user = db.get(User, record.user_id)
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This password reset link is invalid or has expired. Request a new one.",
        )
    return record, user


@router.post("/forgot-password", response_model=PasswordResetRequestedResponse, status_code=status.HTTP_202_ACCEPTED)
def forgot_password(
    payload: PasswordResetRequest,
    db: Annotated[Session, Depends(get_db)],
    request: Request,
):
    """Start a self-service reset.

    The response is identical whether or not the address belongs to an active
    account, so the endpoint cannot be used to discover valid work emails.
    """

    settings = get_settings()
    email = payload.email.strip().lower()
    user = (
        db.query(User)
        .filter(User.email == email, User.is_active.is_(True))
        .first()
    )
    delivered = False
    if user:
        now = datetime.utcnow()
        expires_at = now + timedelta(minutes=settings.password_reset_expire_minutes)
        raw_token = generate_secure_token()
        reset_url = f"{settings.frontend_url}/reset-password?token={raw_token}"
        result = send_password_reset_email(db, user, reset_url, expires_at)
        delivered = result.delivered
        if delivered:
            # Retire older links so only the newest email works.
            db.query(PasswordResetToken).filter(
                PasswordResetToken.user_id == user.id,
                PasswordResetToken.used_at.is_(None),
            ).update({"used_at": now})
            db.add(
                PasswordResetToken(
                    user_id=user.id,
                    token_hash=hash_token(raw_token),
                    expires_at=expires_at,
                    requested_ip=client_ip(request),
                )
            )
        else:
            logger.warning("Password reset email to user %s was not delivered: %s", user.id, result.detail)
    record_audit(
        db,
        action="auth.password_reset_requested",
        entity_type="user",
        entity_id=user.id if user else None,
        actor=user,
        details={
            "email": email,
            "delivery": "sent" if delivered else ("failed" if user else "no_match"),
        },
        ip_address=client_ip(request),
    )
    db.commit()
    return PasswordResetRequestedResponse(
        detail="If that email belongs to an active account, a reset link is on its way.",
        expires_in_minutes=settings.password_reset_expire_minutes,
    )


@router.post("/reset-password/validate", response_model=PasswordResetValidateResponse)
def validate_reset_token(
    payload: PasswordResetValidate,
    db: Annotated[Session, Depends(get_db)],
):
    record, user = _resolve_reset_token(db, payload.token)
    return PasswordResetValidateResponse(email=user.email, expires_at=record.expires_at)


@router.post("/reset-password", status_code=status.HTTP_204_NO_CONTENT)
def reset_password(
    payload: PasswordResetConfirm,
    db: Annotated[Session, Depends(get_db)],
    request: Request,
):
    record, user = _resolve_reset_token(db, payload.token)
    now = datetime.utcnow()
    user.hashed_password = hash_password(payload.new_password)
    user.failed_login_attempts = 0
    user.locked_until = None
    record.used_at = now
    # A reset invalidates every other outstanding link and every live session.
    db.query(PasswordResetToken).filter(
        PasswordResetToken.user_id == user.id,
        PasswordResetToken.used_at.is_(None),
    ).update({"used_at": now})
    sessions = (
        db.query(UserSession)
        .filter(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .all()
    )
    for session in sessions:
        session.revoked_at = now
    record_audit(
        db,
        action="auth.password_reset_completed",
        entity_type="user",
        entity_id=user.id,
        actor=user,
        details={"revoked_sessions": len(sessions)},
        ip_address=client_ip(request),
    )
    db.commit()


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    payload: PasswordChangeRequest,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    request: Request,
):
    if not verify_password(payload.current_password, current_user.hashed_password):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    current_user.hashed_password = hash_password(payload.new_password)
    sessions = (
        db.query(UserSession)
        .filter(UserSession.user_id == current_user.id, UserSession.revoked_at.is_(None))
        .all()
    )
    for session in sessions:
        session.revoked_at = datetime.utcnow()
    record_audit(
        db,
        action="auth.password_changed",
        entity_type="user",
        entity_id=current_user.id,
        actor=current_user,
        ip_address=client_ip(request),
    )
    db.commit()
