"""Remove the client email feature.

Revision ID: 0014_remove_email
Revises: 0013_chat_files
"""
from alembic import op

revision = "0014_remove_email"
down_revision = "0013_chat_files"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_table("email_messages")


def downgrade() -> None:
    raise NotImplementedError("The client email feature has been removed")
