"""Photo album: the user's photos, each with a title, when and a story.

Revision ID: 20261208_34
Revises: 20261208_33
"""

import sqlalchemy as sa
from alembic import op


revision = "20261208_34"
down_revision = "20261208_33"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_photos",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.String(length=255), nullable=False),
        sa.Column("title", sa.String(length=80), nullable=False),
        sa.Column("taken", sa.String(length=60), nullable=True),
        sa.Column("story", sa.Text(), nullable=True),
        sa.Column("content_type", sa.String(length=20), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_user_photos_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_photos")),
    )
    op.create_index("ix_user_photos_user_created", "user_photos", ["user_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_user_photos_user_created", table_name="user_photos")
    op.drop_table("user_photos")
