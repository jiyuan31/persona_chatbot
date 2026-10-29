"""A conversation can start from a saved Journal summary.

Revision ID: 20261028_17
Revises: 20261027_16
"""

import sqlalchemy as sa
from alembic import op


revision = "20261028_17"
down_revision = "20261027_16"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("conversations") as batch_op:
        batch_op.add_column(sa.Column("context_entry_id", sa.String(length=36), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("conversations") as batch_op:
        batch_op.drop_column("context_entry_id")
