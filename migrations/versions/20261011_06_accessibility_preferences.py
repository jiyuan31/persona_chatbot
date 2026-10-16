"""Add persisted accessibility preferences.

Revision ID: 20261011_06
Revises: 20261011_05
"""

from alembic import op
import sqlalchemy as sa


revision = "20261011_06"
down_revision = "20261011_05"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_accessibility_preferences",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.String(length=255), nullable=False),
        sa.Column("values", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_user_accessibility_preferences"),
        sa.UniqueConstraint("user_id", name="uq_user_accessibility_preferences_user_id"),
    )
    op.create_index(
        "ix_user_accessibility_preferences_user_id",
        "user_accessibility_preferences",
        ["user_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_user_accessibility_preferences_user_id",
        table_name="user_accessibility_preferences",
    )
    op.drop_table("user_accessibility_preferences")