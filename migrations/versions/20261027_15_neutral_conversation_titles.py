"""Neutral conversation titles: clear titles that were made from messages.

Titles used to be the user's first message (cut to 60 characters), which
anyone near the screen could read in the sidebar. New conversations get no
automatic title; this clears the old automatic ones so the interface shows
its neutral label instead. Titles the user typed themselves are kept.

Revision ID: 20261027_15
Revises: 20261025_14
"""

import sqlalchemy as sa
from alembic import op


revision = "20261027_15"
down_revision = "20261025_14"
branch_labels = None
depends_on = None

# A copy of the old automatic title rule, so this migration does not
# depend on application code that no longer exists.
TITLE_MAX = 60


def automatic_title(first_message: str) -> str:
    text = " ".join(first_message.split())
    if len(text) <= TITLE_MAX:
        return text
    cut = text[: TITLE_MAX - 1].rsplit(" ", 1)[0] or text[: TITLE_MAX - 1]
    return cut.rstrip(" ,.;:") + "…"


def upgrade() -> None:
    connection = op.get_bind()
    titled = connection.execute(
        sa.text("SELECT id, title FROM conversations WHERE title IS NOT NULL")
    ).all()
    for conversation_id, title in titled:
        first_message = connection.execute(
            sa.text(
                "SELECT content FROM messages"
                " WHERE conversation_id = :conversation_id AND role = 'user'"
                " ORDER BY created_at, id LIMIT 1"
            ),
            {"conversation_id": conversation_id},
        ).scalar_one_or_none()
        if first_message is not None and title == automatic_title(first_message):
            connection.execute(
                sa.text("UPDATE conversations SET title = NULL WHERE id = :conversation_id"),
                {"conversation_id": conversation_id},
            )


def downgrade() -> None:
    # The cleared titles were copies of message text, which is still stored;
    # they are not put back.
    pass
