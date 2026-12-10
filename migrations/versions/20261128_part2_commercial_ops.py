"""Additive Part 2 billing, ledger, AI and operations schema.
Revision ID: 20261128_part2
Revises: c32991eb78fe
"""
revision = "20261128_part2"
down_revision = "c32991eb78fe"
branch_labels = None
depends_on = None

def upgrade():
    from app.models import billing  # noqa: F401
    from app.database.base import Base
    from app.models import entities  # noqa: F401
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind, checkfirst=True)
    if bind.dialect.name == "postgresql":
        op.execute("""
        CREATE OR REPLACE FUNCTION reject_ledger_mutation() RETURNS trigger AS $$
        BEGIN RAISE EXCEPTION 'ledger_entries are immutable'; END;
        $$ LANGUAGE plpgsql;
        """)
        op.execute("""
        CREATE TRIGGER ledger_entries_immutable
        BEFORE UPDATE OR DELETE ON ledger_entries
        FOR EACH ROW EXECUTE FUNCTION reject_ledger_mutation();
        """)

def downgrade():
    # Financial/audit history is intentionally not auto-dropped. Use a reviewed,
    # explicitly approved archival migration if rollback is ever required.
    pass

from alembic import op
