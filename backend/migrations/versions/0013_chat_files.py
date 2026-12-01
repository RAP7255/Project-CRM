"""Wave 3c: file messages and message deletion.

Revision ID: 0013_chat_files
Revises: 0012_chat_statuses
"""
from alembic import op
import sqlalchemy as sa

revision = "0013_chat_files"
down_revision = "0012_chat_statuses"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("kind", sa.String(20), nullable=False, server_default="text"))
    op.add_column("messages", sa.Column("deleted_for_all", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("messages", sa.Column("deleted_at", sa.DateTime(), nullable=True))
    op.create_table(
        "message_hidden",
        sa.Column("message_id", sa.Integer(), sa.ForeignKey("messages.id"), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), primary_key=True),
    )


def downgrade() -> None:
    op.drop_table("message_hidden")
    op.drop_column("messages", "deleted_at")
    op.drop_column("messages", "deleted_for_all")
    op.drop_column("messages", "kind")
