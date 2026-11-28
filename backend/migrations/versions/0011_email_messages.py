"""Wave 4: portal email messages.

Revision ID: 0011_email_messages
Revises: 0010_chat
"""
from alembic import op
import sqlalchemy as sa

revision = "0011_email_messages"
down_revision = "0010_chat"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "email_messages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("recipient_email", sa.String(255), nullable=False),
        sa.Column("cc", sa.Text(), nullable=True),
        sa.Column("bcc", sa.Text(), nullable=True),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("provider_message_id", sa.String(255), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("lead_id", sa.Integer(), sa.ForeignKey("leads.id"), nullable=True),
        sa.Column("opportunity_id", sa.Integer(), sa.ForeignKey("opportunities.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("sent_at", sa.DateTime(), nullable=True),
    )
    for column in ("owner_id", "recipient_email", "status", "lead_id", "opportunity_id", "created_at"):
        op.create_index(f"ix_email_messages_{column}", "email_messages", [column])


def downgrade() -> None:
    for column in ("created_at", "opportunity_id", "lead_id", "status", "recipient_email", "owner_id"):
        op.drop_index(f"ix_email_messages_{column}", table_name="email_messages")
    op.drop_table("email_messages")
