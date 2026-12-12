"""Single-use gift coupons. Only the SHA-256 digest is stored."""
from alembic import op
import sqlalchemy as sa

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade():
    coupons = op.create_table(
        "credit_coupons",
        sa.Column("digest", sa.String(64), primary_key=True),
        sa.Column("amount", sa.Integer, nullable=False),
        sa.Column("redeemed_at", sa.DateTime, nullable=True),
    )
    op.bulk_insert(coupons, [{"digest": "f424c1f043f1376cfde633aa43b4777b0db9ee88f70344f750653fe70fa88e46", "amount": 100}])


def downgrade():
    op.drop_table("credit_coupons")
