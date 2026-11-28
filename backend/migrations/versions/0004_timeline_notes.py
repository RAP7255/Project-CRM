"""Phase B: customer timeline, private/shared notes, and attachments.

Revision ID: 0004_timeline_notes
Revises: 0003_admin_governance
Create Date: 2026-11-28
"""
from alembic import op
import sqlalchemy as sa

revision = "0004_timeline_notes"
down_revision = "0003_admin_governance"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("activities", sa.Column("company_id", sa.Integer(), nullable=True))
    op.add_column("activities", sa.Column("visibility", sa.String(20), nullable=False, server_default="shared"))
    op.add_column("activities", sa.Column("outcome", sa.String(120), nullable=True))
    op.add_column("activities", sa.Column("pain_points", sa.Text(), nullable=True))
    op.add_column("activities", sa.Column("objections", sa.Text(), nullable=True))
    op.add_column("activities", sa.Column("budget_signal", sa.String(120), nullable=True))
    op.add_column("activities", sa.Column("decision_maker", sa.String(255), nullable=True))
    op.add_column("activities", sa.Column("next_action", sa.Text(), nullable=True))
    op.add_column("activities", sa.Column("follow_up_at", sa.DateTime(), nullable=True))
    op.add_column("activities", sa.Column("interaction_at", sa.DateTime(), nullable=True))
    op.create_index("ix_activities_company_id", "activities", ["company_id"])
    op.create_index("ix_activities_visibility", "activities", ["visibility"])
    op.create_index("ix_activities_follow_up_at", "activities", ["follow_up_at"])
    op.create_index("ix_activities_interaction_at", "activities", ["interaction_at"])
    op.create_foreign_key("fk_activities_company_id", "activities", "companies", ["company_id"], ["id"])

    op.create_table(
        "attachments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("activity_id", sa.Integer(), sa.ForeignKey("activities.id"), nullable=False),
        sa.Column("uploaded_by_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("original_name", sa.String(255), nullable=False),
        sa.Column("stored_name", sa.String(255), nullable=False, unique=True),
        sa.Column("content_type", sa.String(120), nullable=True),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("checksum", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_attachments_activity_id", "attachments", ["activity_id"])


def downgrade() -> None:
    op.drop_table("attachments")
    op.drop_constraint("fk_activities_company_id", "activities", type_="foreignkey")
    op.drop_index("ix_activities_interaction_at", table_name="activities")
    op.drop_index("ix_activities_follow_up_at", table_name="activities")
    op.drop_index("ix_activities_visibility", table_name="activities")
    op.drop_index("ix_activities_company_id", table_name="activities")
    op.drop_column("activities", "interaction_at")
    op.drop_column("activities", "follow_up_at")
    op.drop_column("activities", "next_action")
    op.drop_column("activities", "decision_maker")
    op.drop_column("activities", "budget_signal")
    op.drop_column("activities", "objections")
    op.drop_column("activities", "pain_points")
    op.drop_column("activities", "outcome")
    op.drop_column("activities", "visibility")
    op.drop_column("activities", "company_id")
