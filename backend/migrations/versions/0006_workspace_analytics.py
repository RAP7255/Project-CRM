"""Phase D: workspace analytics fields.

Revision ID: 0006_workspace_analytics
Revises: 0005_notification_workflow
Create Date: 2026-11-28
"""
from alembic import op
import sqlalchemy as sa

revision = "0006_workspace_analytics"
down_revision = "0005_notification_workflow"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("opportunities", sa.Column("source", sa.String(100), nullable=True))
    op.create_index("ix_opportunities_source", "opportunities", ["source"])


def downgrade() -> None:
    op.drop_index("ix_opportunities_source", table_name="opportunities")
    op.drop_column("opportunities", "source")
