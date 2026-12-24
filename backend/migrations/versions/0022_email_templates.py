"""Store admin-customised email templates.

Revision ID: 0022_email_templates
Revises: 0021_password_reset
"""
from alembic import op
import sqlalchemy as sa

revision = "0022_email_templates"
down_revision = "0021_password_reset"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "email_templates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("subject", sa.String(length=255), nullable=False),
        sa.Column("html_body", sa.Text(), nullable=False),
        sa.Column(
            "updated_by_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_email_templates_id", "email_templates", ["id"])
    op.create_index("ix_email_templates_key", "email_templates", ["key"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_email_templates_key", table_name="email_templates")
    op.drop_index("ix_email_templates_id", table_name="email_templates")
    op.drop_table("email_templates")
