"""Games without a conversation (the Games page), and which game a safety event came from.

Revision ID: 20261030_21
Revises: 20261030_20
"""

import sqlalchemy as sa
from alembic import op


revision = "20261030_21"
down_revision = "20261030_20"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # A game started from the Games page belongs to no conversation.
    with op.batch_alter_table("game_sessions") as batch_op:
        batch_op.alter_column(
            "conversation_id",
            existing_type=sa.String(length=100),
            nullable=True,
        )

    # A flagged typed answer on the Games page has no conversation to point
    # at, so the safety record names the game session instead.
    with op.batch_alter_table("safety_events") as batch_op:
        batch_op.add_column(sa.Column("game_session_id", sa.UUID(), nullable=True))
        batch_op.create_foreign_key(
            op.f("fk_safety_events_game_session_id_game_sessions"),
            "game_sessions",
            ["game_session_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_index(
            op.f("ix_safety_events_game_session_id"), ["game_session_id"]
        )


def downgrade() -> None:
    with op.batch_alter_table("safety_events") as batch_op:
        batch_op.drop_index(op.f("ix_safety_events_game_session_id"))
        batch_op.drop_constraint(
            op.f("fk_safety_events_game_session_id_game_sessions"), type_="foreignkey"
        )
        batch_op.drop_column("game_session_id")

    # Games-page sessions have nowhere to go once a conversation is required again.
    op.execute("DELETE FROM game_sessions WHERE conversation_id IS NULL")
    with op.batch_alter_table("game_sessions") as batch_op:
        batch_op.alter_column(
            "conversation_id",
            existing_type=sa.String(length=100),
            nullable=False,
        )
