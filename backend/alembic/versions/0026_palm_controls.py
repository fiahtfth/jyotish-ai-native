"""Track saved palm preferences and preserve the first-scan entitlement."""
from alembic import op
import sqlalchemy as sa

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("birth_profiles", sa.Column("palm_enabled", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("birth_profiles", sa.Column("palm_scan_used", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("birth_profiles", sa.Column("palm_revision", sa.Integer(), nullable=False, server_default="0"))
    op.execute("UPDATE birth_profiles SET palm_scan_used = TRUE WHERE palm_analysis IS NOT NULL")


def downgrade():
    with op.batch_alter_table("birth_profiles") as batch:
        batch.drop_column("palm_revision")
        batch.drop_column("palm_scan_used")
        batch.drop_column("palm_enabled")
