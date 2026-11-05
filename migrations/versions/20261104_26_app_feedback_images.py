"""Pictures and screenshots sent with Send feedback reports.

Revision ID: 20261104_26
Revises: 20261104_25
"""

import sqlalchemy as sa
from alembic import op


revision = "20261104_26"
down_revision = "20261104_25"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "app_feedback_images",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("feedback_id", sa.UUID(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("content_type", sa.String(length=20), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "content_type IN ('image/png', 'image/jpeg')",
            name=op.f("ck_app_feedback_images_valid_app_feedback_image_type"),
        ),
        sa.ForeignKeyConstraint(
            ["feedback_id"],
            ["app_feedback.id"],
            name=op.f("fk_app_feedback_images_feedback_id_app_feedback"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_app_feedback_images")),
    )
    op.create_index(op.f("ix_app_feedback_images_feedback_id"), "app_feedback_images", ["feedback_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_app_feedback_images_feedback_id"), table_name="app_feedback_images")
    op.drop_table("app_feedback_images")
