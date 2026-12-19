"""Add study_plans table for Gemini-generated TOEIC study plans."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "study_plans",
        sa.Column("id", UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", UUID(as_uuid=True), nullable=False),
        sa.Column("current_score", sa.Integer(), nullable=False),
        sa.Column("target_score", sa.Integer(), nullable=False),
        sa.Column("duration_value", sa.Integer(), nullable=False),
        sa.Column("duration_unit", sa.String(length=16), nullable=False),
        sa.Column("duration_weeks", sa.Integer(), nullable=False),
        sa.Column("daily_minutes", sa.Integer(), nullable=False),
        sa.Column("weak_areas", JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("use_site_history", sa.Boolean(), nullable=False),
        sa.Column("notes", sa.String(length=300), nullable=False),
        sa.Column("plan_data", JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("completed_task_ids", JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("model_name", sa.String(length=128), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("current_score >= 10 AND current_score <= 985 AND current_score % 5 = 0"),
        sa.CheckConstraint(
            "target_score >= 15 AND target_score <= 990 AND target_score % 5 = 0 "
            "AND target_score > current_score"
        ),
        sa.CheckConstraint("duration_unit IN ('months', 'weeks')"),
        sa.CheckConstraint(
            "duration_value >= 1 AND duration_value <= 52 "
            "AND duration_weeks >= 1 AND duration_weeks <= 52"
        ),
        sa.CheckConstraint("daily_minutes >= 15 AND daily_minutes <= 360"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", name="uq_study_plans_user_id"),
    )


def downgrade() -> None:
    op.drop_table("study_plans")
