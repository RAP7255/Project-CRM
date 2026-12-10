"""Add per-user mail accounts and invitation delivery tracking.

Revision ID: 0018_mail_accounts
Revises: 0017_perf_indexes
"""
from alembic import op
import sqlalchemy as sa

revision = "0018_mail_accounts"
down_revision = "0017_perf_indexes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_mail_accounts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("email_address", sa.String(length=255), nullable=False),
        sa.Column("display_name", sa.String(length=255), nullable=True),
        sa.Column("smtp_host", sa.String(length=255), nullable=False),
        sa.Column("smtp_port", sa.Integer(), nullable=False, server_default="587"),
        sa.Column("smtp_username", sa.String(length=255), nullable=True),
        sa.Column("smtp_password_encrypted", sa.String(length=1024), nullable=True),
        sa.Column("use_tls", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("use_ssl", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("last_verified_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_user_mail_accounts_user_id", "user_mail_accounts", ["user_id"], unique=True)
    op.add_column("user_invites", sa.Column("email_sent_at", sa.DateTime(), nullable=True))
    op.add_column("user_invites", sa.Column("email_last_error", sa.String(length=255), nullable=True))


def downgrade() -> None:
    op.drop_column("user_invites", "email_last_error")
    op.drop_column("user_invites", "email_sent_at")
    op.drop_index("ix_user_mail_accounts_user_id", table_name="user_mail_accounts")
    op.drop_table("user_mail_accounts")
