"""Conversation focus: "Help caring for someone" conversations.

Revision ID: 20261025_13
Revises: 20261024_12
"""

import sqlalchemy as sa
from alembic import op


revision = "20261025_13"
down_revision = "20261024_12"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Batch mode: plain ALTERs on PostgreSQL, a table copy on SQLite.
    # Existing conversations are about the user.
    with op.batch_alter_table("conversations") as batch_op:
        batch_op.add_column(
            sa.Column(
                "focus",
                sa.String(length=20),
                nullable=False,
                server_default="self",
            )
        )
        batch_op.create_check_constraint(
            op.f("ck_conversations_valid_conversation_focus"),
            "focus IN ('self', 'care')",
        )


def downgrade() -> None:
    with op.batch_alter_table("conversations") as batch_op:
        batch_op.drop_constraint(
            op.f("ck_conversations_valid_conversation_focus"),
            type_="check",
        )
        batch_op.drop_column("focus")
