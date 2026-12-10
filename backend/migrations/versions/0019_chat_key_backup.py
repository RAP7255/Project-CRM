"""Add a passphrase-wrapped chat key backup per user.

Revision ID: 0019_chat_key_backup
Revises: 0018_mail_accounts
"""
from alembic import op
import sqlalchemy as sa

revision = "0019_chat_key_backup"
down_revision = "0018_mail_accounts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_chat_key_backups",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("wrapped_secret", sa.Text(), nullable=False),
        sa.Column("salt", sa.String(length=64), nullable=False),
        sa.Column("iv", sa.String(length=64), nullable=False),
        sa.Column("kdf_iterations", sa.Integer(), nullable=False, server_default="600000"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("user_chat_key_backups")
