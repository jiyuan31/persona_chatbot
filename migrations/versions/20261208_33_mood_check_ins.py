"""Mood check-ins: how the user says they feel, with an optional note.

Revision ID: 20261208_33
Revises: 20261208_32
"""

import sqlalchemy as sa
from alembic import op


revision = "20261208_33"
down_revision = "20261208_32"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "mood_check_ins",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.String(length=255), nullable=False),
        sa.Column("feeling", sa.String(length=20), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint(
            "feeling IN ('happy', 'okay', 'tired', 'worried', 'sad', 'lonely')",
            name=op.f("ck_mood_check_ins_valid_mood_check_in_feeling"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_mood_check_ins_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_mood_check_ins")),
    )
    op.create_index("ix_mood_check_ins_user_created", "mood_check_ins", ["user_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_mood_check_ins_user_created", table_name="mood_check_ins")
    op.drop_table("mood_check_ins")
