"""Normalise activities.type to the VARCHAR storage used by the model.

Revision ID: 0015_activity_type_varchar
Revises: 0014_remove_email

The ``ActivityType`` enum is mapped with ``native_enum=False`` so the column is
plain text. A database created with an older model can still carry a native
``activitytype`` enum that lacks the newer values (whatsapp, demo, attachment),
which makes those activity types fail at runtime. This migration aligns every
database with the current model.
"""
from alembic import op

revision = "0015_activity_type_varchar"
down_revision = "0014_remove_email"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE activities ALTER COLUMN type TYPE VARCHAR(30) USING type::text")
    op.execute("DROP TYPE IF EXISTS activitytype")


def downgrade() -> None:
    op.execute("ALTER TABLE activities ALTER COLUMN type TYPE VARCHAR(20) USING type::text")
