"""Add knowledge full-text search index.

Revision ID: 20261010_03
Revises: 20261010_02
"""

from alembic import op


revision = "20261010_03"
down_revision = "20261010_02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            """
            CREATE INDEX ix_knowledge_chunks_fts
            ON knowledge_chunks
            USING GIN (
                to_tsvector(
                    'english',
                    coalesce(heading, '') || ' ' || content
                )
            );
            """
        )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP INDEX IF EXISTS ix_knowledge_chunks_fts;")
