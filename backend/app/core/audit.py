from __future__ import annotations

from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.audit import AuditLog
from app.models.user import User


def client_ip(request: Request | None) -> str | None:
    if request is None:
        return None
    if get_settings().trust_proxy_headers:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()[:64]
        real_ip = request.headers.get("x-real-ip")
        if real_ip:
            return real_ip.strip()[:64]
    return request.client.host[:64] if request.client else None


def record_audit(
    db: Session,
    *,
    action: str,
    entity_type: str,
    actor: User | None = None,
    entity_id: int | None = None,
    details: dict[str, Any] | None = None,
    changes: dict[str, Any] | None = None,
    request_id: str | None = None,
    ip_address: str | None = None,
    success: bool = True,
) -> AuditLog:
    """Queue an audit entry on the current transaction.

    Callers own the commit so an audited change and its log stay atomic.
    """

    entry = AuditLog(
        actor_id=actor.id if actor else None,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        details=details,
        changes=changes,
        request_id=request_id,
        ip_address=ip_address,
        success=success,
    )
    db.add(entry)
    return entry
