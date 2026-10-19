"""Support the two-column conversation interface.

Revision ID: 20261018_08
Revises: 20261018_07
"""

import sqlalchemy as sa
from alembic import op


revision = "20261018_08"
down_revision = "20261018_07"
branch_labels = None
depends_on = None

CK_NAME = "ck_conversations_valid_conversation_status"
NEW_RULE = "status IN ('active', 'completed', 'archived', 'deleted')"
OLD_RULE = "status IN ('active', 'completed', 'archived')"


def _status_check_names() -> list[str]:
    # The table predates Alembic, so look up the real constraint name.
    inspector = sa.inspect(op.get_bind())
    return [
        check["name"]
        for check in inspector.get_check_constraints("conversations")
        if check.get("name") and "status" in (check.get("sqltext") or "")
    ]


def upgrade() -> None:
    columns = {
        column["name"]
        for column in sa.inspect(op.get_bind()).get_columns("conversations")
    }
    # SQLite runs DDL outside the migration transaction, so a failed earlier
    # attempt can leave the column behind; tolerate it.
    if "last_message_at" not in columns:
        op.add_column(
            "conversations",
            sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=True),
        )
    op.execute(
        """
        UPDATE conversations AS c
        SET last_message_at = COALESCE(
            (SELECT MAX(m.created_at) FROM messages AS m
             WHERE m.conversation_id = c.id),
            c.created_at
        )
        WHERE last_message_at IS NULL
        """
    )
    status_checks = _status_check_names()
    # Batch mode: plain ALTERs on PostgreSQL, a table copy on SQLite (which
    # has no ALTER COLUMN or DROP CONSTRAINT).
    with op.batch_alter_table("conversations") as batch_op:
        batch_op.alter_column(
            "last_message_at",
            existing_type=sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        )
        for name in status_checks:
            batch_op.drop_constraint(op.f(name), type_="check")
        batch_op.create_check_constraint(op.f(CK_NAME), NEW_RULE)
    op.create_index(
        "ix_conversations_user_status_last_message",
        "conversations",
        ["user_id", "status", "last_message_at"],
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_messages_conversation_created "
        "ON messages (conversation_id, created_at)"
    )


def downgrade() -> None:
    op.execute("UPDATE conversations SET status = 'archived' WHERE status = 'deleted'")
    op.drop_index(
        "ix_conversations_user_status_last_message",
        table_name="conversations",
    )
    status_checks = _status_check_names()
    with op.batch_alter_table("conversations") as batch_op:
        for name in status_checks:
            batch_op.drop_constraint(op.f(name), type_="check")
        batch_op.create_check_constraint(op.f(CK_NAME), OLD_RULE)
        batch_op.drop_column("last_message_at")
