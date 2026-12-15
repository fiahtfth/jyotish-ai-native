"""Store a palmistry analysis summary on the owning birth profile."""
from alembic import op
import sqlalchemy as sa

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("birth_profiles", sa.Column("palm_analysis", sa.Text, nullable=True))


def downgrade():
    op.drop_column("birth_profiles", "palm_analysis")
