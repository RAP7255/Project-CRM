"""Wave 0: employee IDs for every user, role consolidation, and request audit fields.

Revision ID: 0008_employee_ids_and_audit
Revises: 0007_reports
"""
from __future__ import annotations

import re
from datetime import datetime

from alembic import op
import sqlalchemy as sa

revision = "0008_employee_ids_and_audit"
down_revision = "0007_reports"
branch_labels = None
depends_on = None

PREFIX = {
    "it_admin": "SUP",
    "admin": "MGR",
    "sales_manager": "MGR",
    "sales_admin": "MGR",
    "sales_representative": "AGT",
    "hr_admin": "AGT",
    "viewer": "AGT",
}


def _year(value) -> int:
    if isinstance(value, datetime):
        return value.year
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value).year
        except ValueError:
            pass
    return datetime.utcnow().year


def upgrade() -> None:
    op.add_column("audit_logs", sa.Column("changes", sa.JSON(), nullable=True))
    op.add_column("audit_logs", sa.Column("request_id", sa.String(64), nullable=True))
    op.create_index("ix_audit_logs_request_id", "audit_logs", ["request_id"])

    op.create_table(
        "employee_id_sequences",
        sa.Column("prefix", sa.String(3), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("next_value", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("prefix", "year"),
    )

    bind = op.get_bind()
    # Consolidate to three roles. Legacy accounts are deactivated; a
    # Superadmin must re-assign them before they can be used again.
    bind.execute(sa.text("UPDATE users SET role = 'admin' WHERE role = 'sales_admin'"))
    bind.execute(
        sa.text(
            "UPDATE users SET role = 'sales_representative', is_active = false "
            "WHERE role IN ('hr_admin', 'viewer')"
        )
    )

    rows = bind.execute(
        sa.text("SELECT id, role, employee_id, created_at FROM users ORDER BY created_at, id")
    ).fetchall()
    used: dict[tuple[str, int], int] = {}
    for row in rows:
        match = re.fullmatch(r"(SUP|MGR|AGT)-(\d{4})-(\d{5})", row.employee_id or "")
        if match:
            key = (match.group(1), int(match.group(2)))
            used[key] = max(used.get(key, 0), int(match.group(3)))

    op.drop_index("ix_users_employee_id", table_name="users")
    for row in rows:
        if row.employee_id:
            continue
        prefix = PREFIX.get(row.role, "AGT")
        year = _year(row.created_at)
        key = (prefix, year)
        number = used.get(key, 0) + 1
        used[key] = number
        employee_id = f"{prefix}-{year}-{number:05d}"
        bind.execute(
            sa.text("UPDATE users SET employee_id = :value WHERE id = :id"),
            {"value": employee_id, "id": row.id},
        )

    for (prefix, year), last in used.items():
        bind.execute(
            sa.text(
                "INSERT INTO employee_id_sequences (prefix, year, next_value) "
                "VALUES (:prefix, :year, :next_value)"
            ),
            {"prefix": prefix, "year": year, "next_value": last + 1},
        )
    op.create_index("uq_users_employee_id", "users", ["employee_id"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_users_employee_id", table_name="users")
    op.drop_table("employee_id_sequences")
    op.drop_index("ix_audit_logs_request_id", table_name="audit_logs")
    op.drop_column("audit_logs", "request_id")
    op.drop_column("audit_logs", "changes")
    op.create_index("ix_users_employee_id", "users", ["employee_id"])
