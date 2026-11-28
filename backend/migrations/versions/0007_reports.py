"""Phase E: reporting and lost-deal reasons.

Revision ID: 0007_reports
Revises: 0006_workspace_analytics
Create Date: 2026-11-28
"""
from alembic import op
import sqlalchemy as sa

revision = "0007_reports"
down_revision = "0006_workspace_analytics"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("opportunities", sa.Column("lost_reason", sa.String(255), nullable=True))

    op.create_table(
        "reports",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("period", sa.String(20), nullable=False),
        sa.Column("period_start", sa.DateTime(), nullable=False),
        sa.Column("period_end", sa.DateTime(), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.Column("created_by_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_reports_period", "reports", ["period"])
    op.create_index("ix_reports_period_start", "reports", ["period_start"])
    op.create_index("ix_reports_period_end", "reports", ["period_end"])
    op.create_index("ix_reports_created_by_id", "reports", ["created_by_id"])
    op.create_index("ix_reports_created_at", "reports", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_reports_created_at", table_name="reports")
    op.drop_index("ix_reports_created_by_id", table_name="reports")
    op.drop_index("ix_reports_period_end", table_name="reports")
    op.drop_index("ix_reports_period_start", table_name="reports")
    op.drop_index("ix_reports_period", table_name="reports")
    op.drop_table("reports")
    op.drop_column("opportunities", "lost_reason")
