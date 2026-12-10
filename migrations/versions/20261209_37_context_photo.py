"""Conversations: the album photo they were started from ("Talk about this photo").

Revision ID: 20261209_37
Revises: 20261208_36
"""

import sqlalchemy as sa
from alembic import op


revision = "20261209_37"
down_revision = "20261208_36"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("conversations") as batch:
        batch.add_column(sa.Column("context_photo_id", sa.String(length=36), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("conversations") as batch:
        batch.drop_column("context_photo_id")
