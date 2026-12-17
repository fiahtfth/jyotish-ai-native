"""Optional job-offer study, independent of issued predictions."""
from alembic import op
import sqlalchemy as sa

revision = "0027"
down_revision = "0026"
branch_labels = depends_on = None


def upgrade():
    op.create_table("forecast_trials",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("profile_id", sa.Integer, sa.ForeignKey("birth_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("registered_at", sa.DateTime, nullable=False),
        sa.Column("payload_json", sa.Text, nullable=False),
        sa.Column("payload_sha256", sa.String(64), nullable=False),
        sa.Column("outcome", sa.String(24)),
        sa.Column("event_date", sa.Date),
        sa.Column("outcome_at", sa.DateTime),
        sa.UniqueConstraint("user_id", "event_type", name="uq_trial_user_event"))


def downgrade():
    op.drop_table("forecast_trials")
