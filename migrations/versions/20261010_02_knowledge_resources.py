"""Add curated knowledge resources.

Revision ID: 20261010_02
Revises: 20261010_01
"""

from alembic import op
import sqlalchemy as sa


revision = "20261010_02"
down_revision = "20261010_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "knowledge_resources",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("external_id", sa.String(length=150), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("publisher", sa.String(length=300), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("topic", sa.String(length=100), nullable=False),
        sa.Column("locale", sa.String(length=20), nullable=False, server_default="en-SG"),
        sa.Column("audience", sa.String(length=100), nullable=False, server_default="older_adults"),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="draft"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("published_date", sa.Date(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_by", sa.String(length=255), nullable=True),
        sa.Column("license_notes", sa.Text(), nullable=True),
        sa.Column("metadata", sa.JSON(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("external_id", name="uq_knowledge_resources_external_id"),
        sa.CheckConstraint("status IN ('draft', 'under_review', 'approved', 'retired')", name="valid_knowledge_status"),
    )
    op.create_index(op.f("ix_knowledge_resources_external_id"), "knowledge_resources", ["external_id"], unique=True)
    op.create_index(op.f("ix_knowledge_resources_topic"), "knowledge_resources", ["topic"], unique=False)
    op.create_index(op.f("ix_knowledge_resources_locale"), "knowledge_resources", ["locale"], unique=False)
    op.create_index(op.f("ix_knowledge_resources_status"), "knowledge_resources", ["status"], unique=False)

    op.create_table(
        "knowledge_chunks",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("resource_id", sa.UUID(), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("heading", sa.String(length=500), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=True),
        sa.Column("metadata", sa.JSON(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.ForeignKeyConstraint(["resource_id"], ["knowledge_resources.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("resource_id", "chunk_index", name="ix_knowledge_chunk_resource_index"),
    )
    op.create_index(op.f("ix_knowledge_chunks_resource_id"), "knowledge_chunks", ["resource_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_knowledge_chunks_resource_id"), table_name="knowledge_chunks")
    op.drop_table("knowledge_chunks")
    op.drop_index(op.f("ix_knowledge_resources_status"), table_name="knowledge_resources")
    op.drop_index(op.f("ix_knowledge_resources_locale"), table_name="knowledge_resources")
    op.drop_index(op.f("ix_knowledge_resources_topic"), table_name="knowledge_resources")
    op.drop_index(op.f("ix_knowledge_resources_external_id"), table_name="knowledge_resources")
    op.drop_table("knowledge_resources")
