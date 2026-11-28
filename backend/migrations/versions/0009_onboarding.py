"""Wave 2: first-login onboarding marker.

Revision ID: 0009_onboarding
Revises: 0008_employee_ids_and_audit
"""
from alembic import op
import sqlalchemy as sa

revision = "0009_onboarding"
down_revision = "0008_employee_ids_and_audit"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("onboarding_completed_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "onboarding_completed_at")
