"""Remove fossil persisted kundli opening messages.

Revision ID: 0020
Revises: 0019
"""
from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The backend used to persist a stock assistant opening. The self-profile
    # version contained the distinctive English phrase "drawn up your kundli";
    # family-profile and unknown-birth-time variants used the same narrow
    # opening templates. The client now renders the live personalized greeting
    # outside history, so these rows are fossils. No Hindi variant of this
    # backend-generated opening exists in the codebase.
    # Remove feedback rows first: message_feedback references messages and raw
    # SQL deletes do not pass through the ORM cascade.
    op.execute("""
        DELETE FROM message_feedback
        WHERE message_id IN (
            SELECT id FROM messages
            WHERE role = 'assistant' AND (
                content LIKE '%drawn up your kundli%'
                OR content LIKE 'Namaste%drawn up % kundli% as a Moon chart%'
                OR content LIKE 'Namaste. This is % kundli (%) — % lagna rising, Moon in %'
            )
        )
    """)
    op.execute("""
        DELETE FROM messages
        WHERE role = 'assistant' AND (
            content LIKE '%drawn up your kundli%'
            OR content LIKE 'Namaste%drawn up % kundli% as a Moon chart%'
            OR content LIKE 'Namaste. This is % kundli (%) — % lagna rising, Moon in %'
        )
    """)


def downgrade() -> None:
    # Deleted chat history cannot be reconstructed.
    pass
