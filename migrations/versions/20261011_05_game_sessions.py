"""Add persistent game sessions.

Revision ID: 20261011_05
Revises: 20261011_04
"""

from alembic import op
import sqlalchemy as sa


revision = "20261011_05"
down_revision = "20261011_04"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "game_sessions",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.String(length=255), nullable=False),
        sa.Column("conversation_id", sa.String(length=100), nullable=False),
        sa.Column("game_id", sa.String(length=100), nullable=False),
        sa.Column("game_version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="active", nullable=False),
        sa.Column("state", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint(
            "status IN ('active', 'paused', 'completed', 'cancelled')",
            name="valid_game_session_status",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["conversation_id"], ["conversations.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_game_sessions"),
    )
    op.create_index("ix_game_sessions_user_id", "game_sessions", ["user_id"])
    op.create_index(
        "ix_game_sessions_conversation_id",
        "game_sessions",
        ["conversation_id"],
    )
    op.create_index("ix_game_sessions_game_id", "game_sessions", ["game_id"])
    op.create_index(
        "ix_game_sessions_user_status_updated",
        "game_sessions",
        ["user_id", "status", "updated_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_game_sessions_user_status_updated",
        table_name="game_sessions",
    )
    op.drop_index("ix_game_sessions_game_id", table_name="game_sessions")
    op.drop_index(
        "ix_game_sessions_conversation_id",
        table_name="game_sessions",
    )
    op.drop_index("ix_game_sessions_user_id", table_name="game_sessions")
    op.drop_table("game_sessions")