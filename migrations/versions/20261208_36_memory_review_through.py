"""Conversations: how far "Remember something from today" has looked.

Revision ID: 20261208_36
Revises: 20261208_35
"""

import sqlalchemy as sa
from alembic import op


revision = "20261208_36"
down_revision = "20261208_35"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("conversations") as batch:
        batch.add_column(sa.Column("memory_review_through", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("conversations") as batch:
        batch.drop_column("memory_review_through")
