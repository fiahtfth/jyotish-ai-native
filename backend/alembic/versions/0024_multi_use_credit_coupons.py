"""Allow a coupon to be redeemed once by each account."""
from alembic import op
import sqlalchemy as sa

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("credit_coupons", sa.Column("multi_use", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    # A previously distributed shared code must stay spent on older servers.
    op.execute("UPDATE credit_coupons SET redeemed_at = CURRENT_TIMESTAMP WHERE multi_use")
    op.drop_column("credit_coupons", "multi_use")
