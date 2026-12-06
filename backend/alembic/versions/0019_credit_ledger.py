"""Two-bucket credits balances and audit ledger.

Revision ID: 0019
Revises: 0018
"""
from alembic import op
import sqlalchemy as sa

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "credit_balances",
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("free_credits", sa.Integer, nullable=False, server_default="0"),
        sa.Column("paid_credits", sa.Integer, nullable=False, server_default="0"),
        sa.Column("last_grant_day", sa.Date, nullable=True),
    )
    op.create_table(
        "credit_transactions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("kind", sa.String, nullable=False),
        sa.Column("amount", sa.Integer, nullable=False),
        sa.Column("bucket", sa.String, nullable=False),
        sa.Column("balance_free_after", sa.Integer, nullable=False),
        sa.Column("balance_paid_after", sa.Integer, nullable=False),
        sa.Column("note", sa.Text, nullable=True),
    )
    op.create_index("ix_credit_transactions_user_id", "credit_transactions", ["user_id"])
    op.drop_index("ix_daily_question_usage_user_id", table_name="daily_question_usage")
    op.drop_table("daily_question_usage")


def downgrade() -> None:
    op.create_table(
        "daily_question_usage",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("day", sa.Date, nullable=False),
        sa.Column("count", sa.Integer, nullable=False, server_default="0"),
        sa.UniqueConstraint("user_id", "day", name="uq_daily_question_usage_user_day"),
    )
    op.create_index("ix_daily_question_usage_user_id", "daily_question_usage", ["user_id"])
    op.drop_index("ix_credit_transactions_user_id", table_name="credit_transactions")
    op.drop_table("credit_transactions")
    op.drop_table("credit_balances")
