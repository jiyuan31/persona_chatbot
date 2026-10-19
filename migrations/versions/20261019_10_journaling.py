"""Conversation session types and journal entries.

Revision ID: 20261019_10
Revises: 20261019_09
"""

import sqlalchemy as sa
from alembic import op


revision = "20261019_10"
down_revision = "20261019_09"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Batch mode: plain ALTERs on PostgreSQL, a table copy on SQLite.
    with op.batch_alter_table("conversations") as batch_op:
        batch_op.add_column(
            sa.Column(
                "session_type",
                sa.String(length=20),
                nullable=False,
                server_default="talk",
            )
        )
        batch_op.create_check_constraint(
            op.f("ck_conversations_valid_conversation_session_type"),
            "session_type IN ('talk', 'journal', 'information', 'plan')",
        )

    op.create_table(
        "journal_entries",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=255), nullable=False),
        sa.Column("conversation_id", sa.String(length=100), nullable=True),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("transcript", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('summary', 'entry')",
            name=op.f("ck_journal_entries_valid_journal_entry_kind"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_journal_entries_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name=op.f("fk_journal_entries_conversation_id_conversations"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_journal_entries")),
    )
    op.create_index(
        op.f("ix_journal_entries_user_id"), "journal_entries", ["user_id"]
    )
    op.create_index(
        "ix_journal_entries_user_created",
        "journal_entries",
        ["user_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_journal_entries_user_created", table_name="journal_entries")
    op.drop_index(op.f("ix_journal_entries_user_id"), table_name="journal_entries")
    op.drop_table("journal_entries")
    with op.batch_alter_table("conversations") as batch_op:
        batch_op.drop_constraint(
            op.f("ck_conversations_valid_conversation_session_type"),
            type_="check",
        )
        batch_op.drop_column("session_type")
