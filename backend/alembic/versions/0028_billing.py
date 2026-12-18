"""INR catalogue, purchase receipts and credit source tracking."""
from alembic import op
import sqlalchemy as sa

revision = "0028"
down_revision = "0027"
branch_labels = depends_on = None


def upgrade():
    op.add_column("credit_balances", sa.Column('purchased_credits', sa.Integer, nullable=False, server_default='0'))
    op.add_column("credit_balances", sa.Column('test_credits', sa.Integer, nullable=False, server_default='0'))
    op.add_column("credit_balances", sa.Column('purchases_paused', sa.Boolean, nullable=False, server_default=sa.false()))
    op.add_column("credit_coupons", sa.Column('expires_at', sa.DateTime))
    op.add_column("credit_coupons", sa.Column('max_uses', sa.Integer))
    op.add_column("credit_coupons", sa.Column('uses', sa.Integer, nullable=False, server_default='0'))
    op.add_column("credit_coupons", sa.Column('eligible_user_id', sa.Integer))
    op.add_column("credit_coupons", sa.Column('disabled', sa.Boolean, nullable=False, server_default=sa.false()))
    op.create_table("billing_policies",
        sa.Column('version', sa.Integer, primary_key=True, autoincrement=False),
        sa.Column('config', sa.Text, nullable=False),
        sa.Column('created_at', sa.DateTime, nullable=False),
    )
    op.create_table("billing_audit",
        sa.Column('id', sa.Integer, primary_key=True),
        sa.Column('created_at', sa.DateTime, nullable=False),
        sa.Column('actor', sa.Integer, nullable=False),
        sa.Column('subject', sa.Integer),
        sa.Column('action', sa.String(48), nullable=False),
        sa.Column('reason', sa.String(240), nullable=False),
        sa.Column('reference', sa.String(128), unique=True),
    )
    op.create_table("play_orders",
        sa.Column('id', sa.String(48), primary_key=True),
        sa.Column('user_id', sa.Integer, index=True),
        sa.Column('account', sa.String(64)),
        sa.Column('sku', sa.String(128), nullable=False),
        sa.Column('version', sa.Integer, nullable=False),
        sa.Column('mode', sa.String(8), nullable=False),
        sa.Column('paise', sa.Integer, nullable=False),
        sa.Column('credits', sa.Integer, nullable=False),
        sa.Column('bonus', sa.Integer, nullable=False),
        sa.Column('status', sa.String(32), nullable=False),
        sa.Column('order_id', sa.String(128), unique=True),
        sa.Column('digest', sa.String(64), unique=True),
        sa.Column('ciphertext', sa.Text),
        sa.Column('actual_paise', sa.Integer),
        sa.Column('net_paise', sa.Integer),
        sa.Column('created_at', sa.DateTime, nullable=False),
        sa.Column('granted_at', sa.DateTime),
        sa.Column('consumed_at', sa.DateTime),
        sa.Column('refunded_at', sa.DateTime),
        sa.Column('shortfall', sa.Integer, nullable=False, server_default='0'),
        sa.Column('checked_at', sa.DateTime),
    )
    op.create_table("reading_usage",
        sa.Column('id', sa.Integer, primary_key=True),
        sa.Column('created_at', sa.DateTime, nullable=False, index=True),
        sa.Column('user_id', sa.Integer),
        sa.Column('service', sa.String(32), nullable=False),
        sa.Column('credits', sa.Integer, nullable=False),
        sa.Column('purchased', sa.Integer, nullable=False),
        sa.Column('inputs', sa.Integer, nullable=False),
        sa.Column('outputs', sa.Integer, nullable=False),
    )


def downgrade():
    op.drop_table("reading_usage")
    op.drop_table("play_orders")
    op.drop_table("billing_audit")
    op.drop_table("billing_policies")
    op.drop_column("credit_coupons", "disabled")
    op.drop_column("credit_coupons", "eligible_user_id")
    op.drop_column("credit_coupons", "uses")
    op.drop_column("credit_coupons", "max_uses")
    op.drop_column("credit_coupons", "expires_at")
    op.drop_column("credit_balances", "purchases_paused")
    op.drop_column("credit_balances", "test_credits")
    op.drop_column("credit_balances", "purchased_credits")
