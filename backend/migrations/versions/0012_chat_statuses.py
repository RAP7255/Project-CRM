"""Wave 3b: chat message status tickers and group conversations.

Revision ID: 0012_chat_statuses
Revises: 0011_email_messages
"""
from alembic import op
import sqlalchemy as sa

revision = "0012_chat_statuses"
down_revision = "0011_email_messages"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("conversations", sa.Column("name", sa.String(120), nullable=True))
    op.create_table(
        "message_statuses",
        sa.Column("message_id", sa.Integer(), sa.ForeignKey("messages.id"), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_message_statuses_status", "message_statuses", ["status"])


def downgrade() -> None:
    op.drop_index("ix_message_statuses_status", table_name="message_statuses")
    op.drop_table("message_statuses")
    op.drop_column("conversations", "name")
