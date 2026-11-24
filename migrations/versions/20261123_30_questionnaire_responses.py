"""Optional wellbeing questionnaires the user answers on the Wellbeing check-ins page.

Revision ID: 20261123_30
Revises: 20261117_29
"""

import sqlalchemy as sa
from alembic import op


revision = "20261123_30"
down_revision = "20261117_29"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "questionnaire_responses",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.String(length=255), nullable=False),
        sa.Column("questionnaire", sa.String(length=20), nullable=False),
        sa.Column("answers", sa.JSON(), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("subscores", sa.JSON(), nullable=False),
        sa.Column("band", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_questionnaire_responses_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_questionnaire_responses")),
    )
    op.create_index(op.f("ix_questionnaire_responses_user_id"), "questionnaire_responses", ["user_id"])
    op.create_index(
        "ix_questionnaire_responses_user_kind_created",
        "questionnaire_responses",
        ["user_id", "questionnaire", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_questionnaire_responses_user_kind_created", table_name="questionnaire_responses")
    op.drop_index(op.f("ix_questionnaire_responses_user_id"), table_name="questionnaire_responses")
    op.drop_table("questionnaire_responses")
