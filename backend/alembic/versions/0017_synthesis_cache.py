"""Hash-keyed cache for one-time LLM synthesis of deterministic prose.

Revision ID: 0017
Revises: 0016
"""
from alembic import op
import sqlalchemy as sa

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "synthesis_cache",
        sa.Column("input_hash", sa.String, primary_key=True),
        sa.Column("lang", sa.String, nullable=False),
        sa.Column("input_text", sa.Text, nullable=False),
        sa.Column("output_text", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime),
    )


def downgrade() -> None:
    op.drop_table("synthesis_cache")
