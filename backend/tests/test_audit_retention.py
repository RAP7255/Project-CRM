import os
from dataclasses import replace
from datetime import datetime, timedelta, timezone

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

import pytest
from fastapi import HTTPException

from app.api.admin import list_audit_logs
from app.core.config import get_settings
from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.models import AuditLog, User
from app.models.user import UserRole
from app.services import audit_retention


def setup_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    admin = User(
        email="it@example.com",
        full_name="IT Admin",
        hashed_password=hash_password("adminpass1"),
        role=UserRole.IT_ADMIN,
    )
    db.add(admin)
    db.commit()
    db.refresh(admin)
    return db, admin


def add_log(db, *, action: str, created_at: datetime) -> AuditLog:
    row = AuditLog(
        action=action,
        entity_type="user",
        success=True,
        created_at=created_at,
    )
    db.add(row)
    db.commit()
    return row


def test_audit_logs_filter_by_time_window():
    db, admin = setup_database()
    now = datetime(2026, 12, 18, 12, 0, 0)
    add_log(db, action="log.two_hours", created_at=now - timedelta(hours=2))
    add_log(db, action="log.thirteen_hours", created_at=now - timedelta(hours=13))
    add_log(db, action="log.two_days", created_at=now - timedelta(days=2))
    add_log(db, action="log.forty_days", created_at=now - timedelta(days=40))

    day = list_audit_logs(
        db,
        admin,
        start_at=now - timedelta(hours=24),
        end_at=now,
        limit=100,
        offset=0,
    )
    assert [row.action for row in day] == ["log.two_hours", "log.thirteen_hours"]

    window = list_audit_logs(
        db,
        admin,
        start_at=now - timedelta(hours=3),
        end_at=now,
        limit=100,
        offset=0,
    )
    assert [row.action for row in window] == ["log.two_hours"]

    month = list_audit_logs(
        db,
        admin,
        start_at=now - timedelta(days=30),
        end_at=now,
        limit=100,
        offset=0,
    )
    assert [row.action for row in month] == [
        "log.two_hours",
        "log.thirteen_hours",
        "log.two_days",
    ]
    db.close()


def test_audit_logs_accept_timezone_aware_bounds():
    db, admin = setup_database()
    now = datetime(2026, 12, 18, 12, 0, 0)
    add_log(db, action="log.recent", created_at=now - timedelta(minutes=30))

    rows = list_audit_logs(
        db,
        admin,
        start_at=(now - timedelta(hours=1)).replace(tzinfo=timezone.utc),
        end_at=now.replace(tzinfo=timezone.utc),
        limit=100,
        offset=0,
    )
    assert [row.action for row in rows] == ["log.recent"]
    db.close()


def test_audit_logs_reject_inverted_range():
    db, admin = setup_database()
    with pytest.raises(HTTPException) as error:
        list_audit_logs(
            db,
            admin,
            start_at=datetime(2026, 12, 18, 12, 0, 0),
            end_at=datetime(2026, 12, 18, 11, 0, 0),
            limit=100,
            offset=0,
        )
    assert error.value.status_code == 422
    db.close()


def test_prune_keeps_at_least_one_year_of_audit_logs(monkeypatch):
    db, admin = setup_database()
    now = datetime(2026, 12, 18, 12, 0, 0)
    add_log(db, action="log.old", created_at=now - timedelta(days=400))
    add_log(db, action="log.recent", created_at=now - timedelta(days=300))

    # Even if an operator asks for 30 days, the hard minimum is one year.
    monkeypatch.setattr(
        audit_retention,
        "get_settings",
        lambda: replace(get_settings(), audit_log_retention_days=30),
    )
    assert audit_retention.retention_days() == 365

    deleted = audit_retention.prune_audit_logs(db, now=now)
    db.commit()

    assert deleted == 1
    remaining = [row.action for row in db.query(AuditLog).all()]
    assert remaining == ["log.recent"]
    db.close()
