"""Add IT solutions and software distribution opportunity metadata.

Revision ID: 0016_it_solution_fields
Revises: 0015_activity_type_varchar
"""
from alembic import op
import sqlalchemy as sa

revision = "0016_it_solution_fields"
down_revision = "0015_activity_type_varchar"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("opportunities", sa.Column("solution_type", sa.String(40), nullable=True))
    op.add_column("opportunities", sa.Column("oem_vendor", sa.String(120), nullable=True))
    op.add_column("opportunities", sa.Column("sku_reference", sa.String(120), nullable=True))
    op.add_column("opportunities", sa.Column("license_seats", sa.Integer(), nullable=True))
    op.add_column("opportunities", sa.Column("contract_term_months", sa.Integer(), nullable=True))
    op.add_column("opportunities", sa.Column("renewal_date", sa.DateTime(), nullable=True))
    op.add_column("opportunities", sa.Column("tender_due_date", sa.DateTime(), nullable=True))
    op.add_column("opportunities", sa.Column("quote_reference", sa.String(120), nullable=True))
    op.add_column("opportunities", sa.Column("gross_margin_percent", sa.Numeric(5, 2), nullable=True))
    op.create_index("ix_opportunities_solution_type", "opportunities", ["solution_type"])
    op.create_index("ix_opportunities_oem_vendor", "opportunities", ["oem_vendor"])
    op.create_index("ix_opportunities_renewal_date", "opportunities", ["renewal_date"])
    op.create_index("ix_opportunities_tender_due_date", "opportunities", ["tender_due_date"])


def downgrade() -> None:
    op.drop_index("ix_opportunities_tender_due_date", table_name="opportunities")
    op.drop_index("ix_opportunities_renewal_date", table_name="opportunities")
    op.drop_index("ix_opportunities_oem_vendor", table_name="opportunities")
    op.drop_index("ix_opportunities_solution_type", table_name="opportunities")
    for name in ("gross_margin_percent", "quote_reference", "tender_due_date", "renewal_date", "contract_term_months", "license_seats", "sku_reference", "oem_vendor", "solution_type"):
        op.drop_column("opportunities", name)
