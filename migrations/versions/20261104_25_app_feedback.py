"""Problems and suggestions sent from the Send feedback page.

Revision ID: 20261104_25
Revises: 20261101_24
"""

import sqlalchemy as sa
from alembic import op


revision = "20261104_25"
down_revision = "20261101_24"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "app_feedback",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.String(length=255), nullable=True),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("area", sa.String(length=40), nullable=True),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("user_agent", sa.String(length=300), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint(
            "kind IN ('problem', 'suggestion')",
            name=op.f("ck_app_feedback_valid_app_feedback_kind"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_app_feedback_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_app_feedback")),
    )
    op.create_index(op.f("ix_app_feedback_user_id"), "app_feedback", ["user_id"])
    op.create_index("ix_app_feedback_created", "app_feedback", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_app_feedback_created", table_name="app_feedback")
    op.drop_index(op.f("ix_app_feedback_user_id"), table_name="app_feedback")
    op.drop_table("app_feedback")
