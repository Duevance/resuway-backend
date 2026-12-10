"""Persist Resume Studio ATS reports."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261205_resume_studio_reports"
down_revision = "20261130_resuway_fresh"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table(
        "ats_reports",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("resume_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("resumes.id", ondelete="SET NULL"), nullable=True),
        sa.Column("mode", sa.String(length=24), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("report", sa.JSON(), nullable=False),
        sa.Column("source_text", sa.Text(), nullable=True),
        sa.Column("job_description", sa.Text(), nullable=True),
    )
    op.create_index("ix_ats_reports_user_id","ats_reports",["user_id"])
    op.create_index("ix_ats_reports_resume_id","ats_reports",["resume_id"])
    op.create_index("ix_ats_reports_mode","ats_reports",["mode"])

def downgrade():
    op.drop_index("ix_ats_reports_mode",table_name="ats_reports")
    op.drop_index("ix_ats_reports_resume_id",table_name="ats_reports")
    op.drop_index("ix_ats_reports_user_id",table_name="ats_reports")
    op.drop_table("ats_reports")
