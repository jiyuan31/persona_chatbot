"""Put archived conversations back in the conversation list.

The interface no longer offers archiving: for older users and caregivers a
conversation that leaves the list looked lost, and "archive" next to
"delete" was one more choice to understand. Conversations archived before
are made active again so none stays out of sight. The "archived" status
itself is kept (the API still accepts it), so nothing else changes.

Revision ID: 20261029_19
Revises: 20261028_18
"""

from alembic import op


revision = "20261029_19"
down_revision = "20261028_18"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # updated_at is left as it is: the list is ordered by last message, and
    # restoring must not move a conversation to the top.
    op.execute("UPDATE conversations SET status = 'active' WHERE status = 'archived'")


def downgrade() -> None:
    # Which conversations were archived is not recorded; nothing to undo.
    pass
