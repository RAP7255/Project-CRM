"""Phase C: notification workflow, preferences, and escalation metadata.

Revision ID: 0005_notification_workflow
Revises: 0004_timeline_notes
Create Date: 2026-11-28
"""
from alembic import op
import sqlalchemy as sa

revision = "0005_notification_workflow"
down_revision = "0004_timeline_notes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("notifications", sa.Column("event", sa.String(80), nullable=False, server_default="system"))
    op.add_column("notifications", sa.Column("channel", sa.String(20), nullable=False, server_default="in_app"))
    op.add_column("notifications", sa.Column("severity", sa.String(20), nullable=False, server_default="info"))
    op.add_column("notifications", sa.Column("entity_type", sa.String(50), nullable=True))
    op.add_column("notifications", sa.Column("entity_id", sa.Integer(), nullable=True))
    op.add_column("notifications", sa.Column("link", sa.String(255), nullable=True))
    op.create_index("ix_notifications_event", "notifications", ["event"])
    op.create_index("ix_notifications_created_at", "notifications", ["created_at"])

    op.create_table(
        "notification_preferences",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("event", sa.String(80), nullable=False),
        sa.Column("channel", sa.String(20), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("user_id", "event", "channel", name="uq_notification_preferences_user_event_channel"),
    )
    op.create_index("ix_notification_preferences_user_id", "notification_preferences", ["user_id"])


def downgrade() -> None:
    op.drop_table("notification_preferences")
    op.drop_index("ix_notifications_created_at", table_name="notifications")
    op.drop_index("ix_notifications_event", table_name="notifications")
    op.drop_column("notifications", "link")
    op.drop_column("notifications", "entity_id")
    op.drop_column("notifications", "entity_type")
    op.drop_column("notifications", "severity")
    op.drop_column("notifications", "channel")
    op.drop_column("notifications", "event")
