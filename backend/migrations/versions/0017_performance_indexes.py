"""Add composite and foreign-key indexes for hot lead/activity/opportunity
queries (owner scoping, stage/status filters, and timeline lookups).

Revision ID: 0017_perf_indexes
Revises: 0016_it_solution_fields
"""
from alembic import op

revision = "0017_perf_indexes"
down_revision = "0016_it_solution_fields"
branch_labels = None
depends_on = None

INDEXES: list[tuple[str, str, list[str]]] = [
    ("ix_leads_owner_id", "leads", ["owner_id"]),
    ("ix_leads_status", "leads", ["status"]),
    ("ix_leads_is_archived", "leads", ["is_archived"]),
    ("ix_leads_owner_status", "leads", ["owner_id", "status"]),
    ("ix_leads_owner_archived", "leads", ["owner_id", "is_archived"]),
    ("ix_activities_owner_id", "activities", ["owner_id"]),
    ("ix_activities_lead_id", "activities", ["lead_id"]),
    ("ix_activities_opportunity_id", "activities", ["opportunity_id"]),
    ("ix_activities_owner_completed", "activities", ["owner_id", "is_completed"]),
    ("ix_opportunities_owner_id", "opportunities", ["owner_id"]),
    ("ix_opportunities_stage", "opportunities", ["stage"]),
    ("ix_opportunities_owner_stage", "opportunities", ["owner_id", "stage"]),
    ("ix_opportunities_owner_renewal", "opportunities", ["owner_id", "renewal_date"]),
    ("ix_opportunities_owner_tender", "opportunities", ["owner_id", "tender_due_date"]),
]


def upgrade() -> None:
    for name, table, columns in INDEXES:
        op.execute(f'CREATE INDEX IF NOT EXISTS {name} ON {table} ({", ".join(columns)})')


def downgrade() -> None:
    for name, _table, _columns in reversed(INDEXES):
        op.execute(f"DROP INDEX IF EXISTS {name}")
