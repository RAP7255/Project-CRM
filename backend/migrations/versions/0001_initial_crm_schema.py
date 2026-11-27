"""Create the initial CRM schema.

Revision ID: 0001_initial_crm_schema
Revises:
Create Date: 2026-11-27
"""
from alembic import op
import sqlalchemy as sa

revision = "0001_initial_crm_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table("users", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("email", sa.String(255), nullable=False, unique=True), sa.Column("full_name", sa.String(255), nullable=False), sa.Column("hashed_password", sa.String(255), nullable=False), sa.Column("is_active", sa.Boolean(), nullable=False), sa.Column("role", sa.String(50), nullable=False), sa.Column("created_at", sa.DateTime(), nullable=False), sa.Column("updated_at", sa.DateTime(), nullable=False))
    op.create_index("ix_users_email", "users", ["email"])
    op.create_table("companies", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("name", sa.String(255), nullable=False), sa.Column("website", sa.String(255)), sa.Column("industry", sa.String(120)), sa.Column("phone", sa.String(50)), sa.Column("address", sa.Text()), sa.Column("created_at", sa.DateTime(), nullable=False), sa.Column("updated_at", sa.DateTime(), nullable=False))
    op.create_index("ix_companies_name", "companies", ["name"])
    op.create_table("contacts", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("first_name", sa.String(100), nullable=False), sa.Column("last_name", sa.String(100), nullable=False), sa.Column("email", sa.String(255)), sa.Column("phone", sa.String(50)), sa.Column("title", sa.String(120)), sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id")), sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id")), sa.Column("created_at", sa.DateTime(), nullable=False), sa.Column("updated_at", sa.DateTime(), nullable=False))
    op.create_index("ix_contacts_email", "contacts", ["email"])
    op.create_table("leads", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("first_name", sa.String(100), nullable=False), sa.Column("last_name", sa.String(100), nullable=False), sa.Column("email", sa.String(255)), sa.Column("phone", sa.String(50)), sa.Column("source", sa.String(100)), sa.Column("status", sa.String(20), nullable=False), sa.Column("notes", sa.Text()), sa.Column("is_archived", sa.Boolean(), nullable=False), sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id")), sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id")), sa.Column("created_at", sa.DateTime(), nullable=False), sa.Column("updated_at", sa.DateTime(), nullable=False))
    op.create_index("ix_leads_email", "leads", ["email"])
    op.create_table("opportunities", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("name", sa.String(255), nullable=False), sa.Column("amount", sa.Numeric(12, 2)), sa.Column("stage", sa.String(20), nullable=False), sa.Column("probability", sa.Integer(), nullable=False), sa.Column("expected_close_date", sa.DateTime()), sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id")), sa.Column("contact_id", sa.Integer(), sa.ForeignKey("contacts.id")), sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id")), sa.Column("created_at", sa.DateTime(), nullable=False), sa.Column("updated_at", sa.DateTime(), nullable=False))
    op.create_table("activities", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("type", sa.String(20), nullable=False), sa.Column("subject", sa.String(255), nullable=False), sa.Column("description", sa.Text()), sa.Column("due_at", sa.DateTime()), sa.Column("completed_at", sa.DateTime()), sa.Column("is_completed", sa.Boolean(), nullable=False), sa.Column("lead_id", sa.Integer(), sa.ForeignKey("leads.id")), sa.Column("contact_id", sa.Integer(), sa.ForeignKey("contacts.id")), sa.Column("opportunity_id", sa.Integer(), sa.ForeignKey("opportunities.id")), sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False), sa.Column("created_at", sa.DateTime(), nullable=False), sa.Column("updated_at", sa.DateTime(), nullable=False))
    op.create_table("notifications", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False), sa.Column("title", sa.String(255), nullable=False), sa.Column("body", sa.Text()), sa.Column("kind", sa.String(50), nullable=False), sa.Column("is_read", sa.Boolean(), nullable=False), sa.Column("created_at", sa.DateTime(), nullable=False))
    op.create_index("ix_notifications_user_id", "notifications", ["user_id"])


def downgrade() -> None:
    op.drop_table("notifications")
    op.drop_table("activities")
    op.drop_table("opportunities")
    op.drop_table("leads")
    op.drop_table("contacts")
    op.drop_table("companies")
    op.drop_table("users")
