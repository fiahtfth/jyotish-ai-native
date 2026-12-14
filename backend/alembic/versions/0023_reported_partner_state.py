"""Store a reported partner home state on the owning birth profile."""
from alembic import op
import sqlalchemy as sa

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("birth_profiles", sa.Column("reported_partner_state", sa.String(80), nullable=True))


def downgrade():
    op.drop_column("birth_profiles", "reported_partner_state")
