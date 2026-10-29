"""Purge conversations that were deleted before deletion was permanent.

Deleting a saved conversation used to mark it "deleted" and keep every
message, although the interface says "This cannot be undone". Deletion now
removes the rows; this removes the ones already marked, the same way
(ConversationRepository.delete_saved): memories the user confirmed are kept,
detached; unanswered memory offers, messages, summaries and state go; journal
entries and safety records are kept, detached.

Revision ID: 20261027_16
Revises: 20261027_15
"""

import sqlalchemy as sa
from alembic import op


revision = "20261027_16"
down_revision = "20261027_15"
branch_labels = None
depends_on = None

DELETED = "SELECT id FROM conversations WHERE status = 'deleted'"


def upgrade() -> None:
    connection = op.get_bind()
    for table in (
        "messages",
        "conversation_summaries",
        "conversation_states",
        "game_sessions",
        "activity_interactions",
    ):
        connection.execute(
            sa.text(f"DELETE FROM {table} WHERE conversation_id IN ({DELETED})")
        )
    connection.execute(
        sa.text(
            "DELETE FROM user_memories WHERE status = 'pending'"
            f" AND source_conversation_id IN ({DELETED})"
        )
    )
    connection.execute(
        sa.text(
            "UPDATE user_memories SET source_conversation_id = NULL, source_message_id = NULL"
            f" WHERE source_conversation_id IN ({DELETED})"
        )
    )
    for table in ("journal_entries", "safety_events"):
        connection.execute(
            sa.text(
                f"UPDATE {table} SET conversation_id = NULL"
                f" WHERE conversation_id IN ({DELETED})"
            )
        )
    connection.execute(sa.text("DELETE FROM conversations WHERE status = 'deleted'"))


def downgrade() -> None:
    # The purged rows are gone; there is nothing to restore.
    pass
