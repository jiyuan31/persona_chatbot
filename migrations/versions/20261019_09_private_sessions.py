"""Private (ephemeral) conversations.

Revision ID: 20261019_09
Revises: 20261018_08
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID


revision = "20261019_09"
down_revision = "20261018_08"
branch_labels = None
depends_on = None

FK_NAME = "fk_safety_events_conversation_id_conversations"
# SQLite's table copy would otherwise reflect the UUID id column as NUMERIC.
SAFETY_EVENTS_REFLECT = [sa.Column("id", UUID(as_uuid=True), primary_key=True)]


def upgrade() -> None:
    # Batch mode: plain ALTERs on PostgreSQL, a table copy on SQLite.
    with op.batch_alter_table("conversations") as batch_op:
        batch_op.add_column(
            sa.Column(
                "privacy_mode",
                sa.String(length=20),
                nullable=False,
                server_default="saved",
            )
        )
        batch_op.add_column(
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.create_check_constraint(
            op.f("ck_conversations_valid_conversation_privacy_mode"),
            "privacy_mode IN ('saved', 'ephemeral')",
        )
    op.create_index(
        "ix_conversations_privacy_expires",
        "conversations",
        ["privacy_mode", "expires_at"],
    )

    # Safety records keep no message text; let them outlive a purged
    # private conversation instead of being deleted with it.
    with op.batch_alter_table("safety_events", reflect_args=SAFETY_EVENTS_REFLECT) as batch_op:
        batch_op.drop_constraint(op.f(FK_NAME), type_="foreignkey")
        batch_op.alter_column(
            "conversation_id",
            existing_type=sa.String(length=100),
            nullable=True,
        )
        batch_op.create_foreign_key(
            op.f(FK_NAME),
            "conversations",
            ["conversation_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    # Safety records left behind by purged private conversations have no
    # conversation and cannot satisfy NOT NULL again, so they are removed.
    op.execute("DELETE FROM safety_events WHERE conversation_id IS NULL")
    with op.batch_alter_table("safety_events", reflect_args=SAFETY_EVENTS_REFLECT) as batch_op:
        batch_op.drop_constraint(op.f(FK_NAME), type_="foreignkey")
        batch_op.alter_column(
            "conversation_id",
            existing_type=sa.String(length=100),
            nullable=False,
        )
        batch_op.create_foreign_key(
            op.f(FK_NAME),
            "conversations",
            ["conversation_id"],
            ["id"],
            ondelete="CASCADE",
        )
    op.drop_index("ix_conversations_privacy_expires", table_name="conversations")
    with op.batch_alter_table("conversations") as batch_op:
        batch_op.drop_constraint(
            op.f("ck_conversations_valid_conversation_privacy_mode"),
            type_="check",
        )
        batch_op.drop_column("expires_at")
        batch_op.drop_column("privacy_mode")
