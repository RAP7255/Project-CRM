"""Add teams and user hierarchy for admin-managed CRM access.

Revision ID: 0002_teams_and_user_hierarchy
Revises: 0001_initial_crm_schema
Create Date: 2026-11-28
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_teams_and_user_hierarchy"
down_revision = "0001_initial_crm_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "teams",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False, unique=True),
        sa.Column("department", sa.String(120), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_teams_name", "teams", ["name"])
    op.add_column("users", sa.Column("team_id", sa.Integer(), nullable=True))
    op.add_column("users", sa.Column("manager_id", sa.Integer(), nullable=True))
    op.create_index("ix_users_team_id", "users", ["team_id"])
    op.create_index("ix_users_manager_id", "users", ["manager_id"])
    op.create_foreign_key("fk_users_team_id", "users", "teams", ["team_id"], ["id"])
    op.create_foreign_key("fk_users_manager_id", "users", "users", ["manager_id"], ["id"])


def downgrade() -> None:
    op.drop_constraint("fk_users_manager_id", "users", type_="foreignkey")
    op.drop_constraint("fk_users_team_id", "users", type_="foreignkey")
    op.drop_index("ix_users_manager_id", table_name="users")
    op.drop_index("ix_users_team_id", table_name="users")
    op.drop_column("users", "manager_id")
    op.drop_column("users", "team_id")
    op.drop_table("teams")
