"""Deduplicate gift receipts without changing existing credit balances."""
from alembic import op
import sqlalchemy as sa

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("credit_transactions", sa.Column("gift_reference", sa.String(96), nullable=True))
    op.create_index("ix_credit_transactions_gift_reference", "credit_transactions", ["gift_reference"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_credit_transactions_gift_reference", table_name="credit_transactions")
    op.drop_column("credit_transactions", "gift_reference")
