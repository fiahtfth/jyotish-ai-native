"""Per-user daily chat question usage.

Revision ID: 0018
Revises: 0017
"""
from alembic import op
import sqlalchemy as sa

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "daily_question_usage",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("day", sa.Date, nullable=False),
        sa.Column("count", sa.Integer, nullable=False, server_default="0"),
        sa.UniqueConstraint("user_id", "day", name="uq_daily_question_usage_user_day"),
    )
    op.create_index("ix_daily_question_usage_user_id", "daily_question_usage", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_daily_question_usage_user_id", table_name="daily_question_usage")
    op.drop_table("daily_question_usage")
