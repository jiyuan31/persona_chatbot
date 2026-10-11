"""Add curated activities and interaction history.

Revision ID: 20261011_04
Revises: 20261010_03
"""

from alembic import op
import sqlalchemy as sa


revision = "20261011_04"
down_revision = "20261010_03"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "activities",
        sa.Column("id", sa.String(length=100), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("category", sa.String(length=100), nullable=False),
        sa.Column("locale", sa.String(length=20), server_default="en-SG", nullable=False),
        sa.Column("status", sa.String(length=30), server_default="draft", nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("duration_text", sa.String(length=100), nullable=True),
        sa.Column("intensity", sa.String(length=30), server_default="light", nullable=False),
        sa.Column("instructions", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("precautions", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("stop_conditions", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("eligibility_rules", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("reviewer", sa.String(length=255), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint(
            "status IN ('draft', 'under_review', 'approved', 'retired')",
            name="valid_activity_status",
        ),
        sa.CheckConstraint(
            "intensity IN ('very_light', 'light', 'moderate')",
            name="valid_activity_intensity",
        ),
        sa.CheckConstraint(
            "status != 'approved' OR "
            "(reviewer IS NOT NULL AND reviewed_at IS NOT NULL)",
            name="approved_activity_has_reviewer",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_activities"),
    )
    op.create_index(
        "ix_activities_category", "activities", ["category"]
    )
    op.create_index("ix_activities_locale", "activities", ["locale"])
    op.create_index("ix_activities_status", "activities", ["status"])
    op.create_index(
        "ix_activities_eligibility",
        "activities",
        ["status", "locale", "category"],
    )

    op.create_table(
        "activity_media",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("activity_id", sa.String(length=100), nullable=False),
        sa.Column("media_type", sa.String(length=30), nullable=False),
        sa.Column("media_url", sa.Text(), nullable=False),
        sa.Column("thumbnail_url", sa.Text(), nullable=True),
        sa.Column("alt_text", sa.Text(), nullable=False),
        sa.Column("caption", sa.Text(), nullable=True),
        sa.Column("review_status", sa.String(length=30), server_default="draft", nullable=False),
        sa.Column("reviewer", sa.String(length=255), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("display_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint(
            "media_type IN ('image', 'video', 'animation')",
            name="valid_activity_media_type",
        ),
        sa.CheckConstraint(
            "review_status IN ('draft', 'approved', 'retired')",
            name="valid_activity_media_status",
        ),
        sa.CheckConstraint(
            "review_status != 'approved' OR "
            "(reviewer IS NOT NULL AND reviewed_at IS NOT NULL)",
            name="approved_activity_media_has_reviewer",
        ),
        sa.ForeignKeyConstraint(
            ["activity_id"], ["activities.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_activity_media"),
    )
    op.create_index(
        "ix_activity_media_activity_id", "activity_media", ["activity_id"]
    )
    op.create_index(
        "ix_activity_media_approval_order",
        "activity_media",
        ["activity_id", "review_status", "display_order"],
    )

    op.create_table(
        "activity_interactions",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.String(length=255), nullable=False),
        sa.Column("conversation_id", sa.String(length=100), nullable=False),
        sa.Column("activity_id", sa.String(length=100), nullable=False),
        sa.Column("activity_version", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(length=30), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "action IN ('shown', 'accepted', 'later', 'declined', "
            "'started', 'completed', 'stopped')",
            name="valid_activity_action",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["conversation_id"], ["conversations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["activity_id"], ["activities.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_activity_interactions"),
    )
    op.create_index(
        "ix_activity_interactions_user_id",
        "activity_interactions",
        ["user_id"],
    )
    op.create_index(
        "ix_activity_interactions_conversation_id",
        "activity_interactions",
        ["conversation_id"],
    )
    op.create_index(
        "ix_activity_interactions_activity_id",
        "activity_interactions",
        ["activity_id"],
    )
    op.create_index(
        "ix_activity_interactions_user_action_created",
        "activity_interactions",
        ["user_id", "action", "created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_activity_interactions_user_action_created",
        table_name="activity_interactions",
    )
    op.drop_index(
        "ix_activity_interactions_activity_id",
        table_name="activity_interactions",
    )
    op.drop_index(
        "ix_activity_interactions_conversation_id",
        table_name="activity_interactions",
    )
    op.drop_index(
        "ix_activity_interactions_user_id",
        table_name="activity_interactions",
    )
    op.drop_table("activity_interactions")
    op.drop_index(
        "ix_activity_media_approval_order", table_name="activity_media"
    )
    op.drop_index("ix_activity_media_activity_id", table_name="activity_media")
    op.drop_table("activity_media")
    op.drop_index("ix_activities_eligibility", table_name="activities")
    op.drop_index("ix_activities_status", table_name="activities")
    op.drop_index("ix_activities_locale", table_name="activities")
    op.drop_index("ix_activities_category", table_name="activities")
    op.drop_table("activities")