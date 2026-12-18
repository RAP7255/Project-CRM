"""Audit log retention.

Audit rows are a compliance record, so they are never removed before the
retention window elapses. The default and hard minimum is one year; operators
may keep them longer by raising ``AUDIT_LOG_RETENTION_DAYS``. The scheduler
prunes only rows older than the window, which keeps free-tier databases from
growing without bound while still guaranteeing a 12-month trail.
"""

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.audit import AuditLog

MIN_RETENTION_DAYS = 365


def retention_days() -> int:
    return max(MIN_RETENTION_DAYS, get_settings().audit_log_retention_days)


def prune_audit_logs(db: Session, *, now: datetime | None = None) -> int:
    """Delete audit rows older than the retention window. Caller commits."""

    cutoff = (now or datetime.utcnow()) - timedelta(days=retention_days())
    deleted = (
        db.query(AuditLog)
        .filter(AuditLog.created_at < cutoff)
        .delete(synchronize_session=False)
    )
    return int(deleted or 0)
