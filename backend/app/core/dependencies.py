from datetime import datetime
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.core.access import require_business_access
from app.core.database import get_db
from app.core.security import decode_access_token
from app.models.session import UserSession
from app.models.user import User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")

credentials_error = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Could not validate credentials",
    headers={"WWW-Authenticate": "Bearer"},
)


def authenticate_token(token: str, db: Session) -> User | None:
    try:
        payload = decode_access_token(token)
    except Exception:
        return None

    subject = payload.get("sub")
    try:
        user_id = int(subject)
    except (TypeError, ValueError):
        # Tokens issued before the switch to numeric subjects (or forged ones)
        # are rejected; the client silently refreshes and gets a new token.
        return None

    session_id = payload.get("sid")
    session = None
    if session_id is not None:
        try:
            session = db.get(UserSession, int(session_id))
        except (TypeError, ValueError):
            return None
        if not session or session.revoked_at is not None or session.expires_at < datetime.utcnow():
            return None

    user = db.get(User, user_id)
    if not user or not user.is_active:
        return None

    # Track activity for the account-sessions screen. Only commits when more
    # than a minute has passed to avoid a write on every single request.
    if session is not None:
        now = datetime.utcnow()
        if session.last_used_at is None or (now - session.last_used_at).total_seconds() > 60:
            session.last_used_at = now
            try:
                db.commit()
            except Exception:
                db.rollback()
    return user


def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)], db: Annotated[Session, Depends(get_db)]
) -> User:
    user = authenticate_token(token, db)
    if not user:
        raise credentials_error
    return user


def business_user(current_user: Annotated[User, Depends(get_current_user)]) -> User:
    """Only Manager and Sales Agent accounts may touch customer data."""

    return require_business_access(current_user)


def require_roles(*roles: str):
    def validate_roles(current_user: Annotated[User, Depends(get_current_user)]) -> User:
        if current_user.role not in roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
        return current_user

    return validate_roles
