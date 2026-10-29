"""Add the reviewed directory of real community groups ("Find a group").

Revision ID: 20261028_18
Revises: 20261028_17
"""

from alembic import op
import sqlalchemy as sa


revision = "20261028_18"
down_revision = "20261028_17"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "community_groups",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("external_id", sa.String(length=150), nullable=False),
        sa.Column("name", sa.String(length=300), nullable=False),
        sa.Column("organization", sa.String(length=300), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("formats", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("topics", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("cost", sa.String(length=20), nullable=False),
        sa.Column("how_to_join", sa.Text(), nullable=False),
        sa.Column("phone", sa.String(length=50), nullable=True),
        sa.Column("website", sa.Text(), nullable=False),
        sa.Column("area", sa.String(length=300), nullable=False),
        sa.Column("hours", sa.String(length=300), nullable=True),
        sa.Column("eligibility", sa.String(length=300), nullable=True),
        sa.Column("locale", sa.String(length=20), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=30), server_default="draft", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_by", sa.String(length=255), nullable=True),
        sa.Column("metadata", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint(
            "status IN ('draft', 'under_review', 'approved', 'retired')",
            name="valid_community_group_status",
        ),
        sa.CheckConstraint(
            "cost IN ('free', 'low_cost', 'varies')",
            name="valid_community_group_cost",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_community_groups"),
    )
    op.create_index(
        "ix_community_groups_external_id", "community_groups", ["external_id"], unique=True
    )
    op.create_index("ix_community_groups_locale", "community_groups", ["locale"])
    op.create_index("ix_community_groups_status", "community_groups", ["status"])


def downgrade() -> None:
    op.drop_index("ix_community_groups_status", table_name="community_groups")
    op.drop_index("ix_community_groups_locale", table_name="community_groups")
    op.drop_index("ix_community_groups_external_id", table_name="community_groups")
    op.drop_table("community_groups")
