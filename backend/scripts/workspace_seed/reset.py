"""Clear all workspace tables while preserving the existing Nexus Superadmin.

The reset is intentionally exhaustive: every table registered on the SQLAlchemy
metadata is cleared, including users, customer records, activities, audit logs,
notifications, reports, and encrypted chat metadata. Alembic's version table is
left untouched so the schema revision stays recorded.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import inspect as sa_inspect
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import Base
import app.models  # noqa: F401  (register every table on Base.metadata)
from app.models.user import User, UserRole

PRESERVED_EMAIL = "nexus@clarity.com"


def preserve_nexus(db: Session) -> dict[str, Any] | None:
    """Capture the Nexus account, including its password hash, before a wipe."""

    nexus = (
        db.query(User)
        .filter(User.email == PRESERVED_EMAIL, User.role == UserRole.IT_ADMIN)
        .first()
    )
    if nexus is None:
        return None
    return {
        "email": nexus.email,
        "full_name": nexus.full_name or "Nexus",
        "hashed_password": nexus.hashed_password,
        "employee_id": nexus.employee_id,
        "created_at": nexus.created_at,
        "last_login_at": nexus.last_login_at,
    }


def _workspace_table_names(db: Session) -> list[str]:
    inspector = sa_inspect(db.get_bind())
    existing = set(inspector.get_table_names())
    # ``sorted_tables`` is ordered parents-first; reversing it keeps child
    # records ahead of parents for engines without TRUNCATE ... CASCADE.
    ordered = [table.name for table in Base.metadata.sorted_tables if table.name in existing]
    return list(reversed(ordered))


def clear_workspace(db: Session) -> list[str]:
    """Remove every row in every workspace table and reset identity counters."""

    db.commit()
    tables = _workspace_table_names(db)
    dialect = db.get_bind().dialect.name

    if dialect == "postgresql":
        if tables:
            quoted = ", ".join(f'"{name}"' for name in tables)
            db.execute(text(f"TRUNCATE TABLE {quoted} RESTART IDENTITY CASCADE"))
    elif dialect == "sqlite":
        # SQLite only honours foreign_keys pragma outside an open transaction.
        db.execute(text("PRAGMA foreign_keys=OFF"))
        for name in tables:
            db.execute(text(f'DELETE FROM "{name}"'))
        has_sequence = db.execute(
            text(
                "SELECT name FROM sqlite_master "
                "WHERE type='table' AND name='sqlite_sequence'"
            )
        ).first()
        if has_sequence:
            db.execute(text("DELETE FROM sqlite_sequence"))
        db.commit()
        db.execute(text("PRAGMA foreign_keys=ON"))
    else:  # pragma: no cover - only PostgreSQL and SQLite are supported targets
        raise RuntimeError(f"Unsupported database dialect for reset: {dialect}")

    db.flush()
    db.expire_all()
    return tables


def reset_workspace(db: Session) -> dict[str, Any] | None:
    """Snapshot Nexus and then clear the complete workspace database."""

    nexus = preserve_nexus(db)
    clear_workspace(db)
    return nexus
