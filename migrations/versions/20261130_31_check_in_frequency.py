"""Check-in frequency setting: how often the app asks how the user is.

Revision ID: 20261130_31
Revises: 20261123_30
"""

import sqlalchemy as sa
from alembic import op


revision = "20261130_31"
down_revision = "20261123_30"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Batch mode: plain ALTERs on PostgreSQL, a table copy on SQLite.
    # Everyone was asked daily before, so existing users stay on "daily".
    with op.batch_alter_table("user_memory_settings") as batch_op:
        batch_op.add_column(
            sa.Column(
                "check_in_frequency",
                sa.String(length=20),
                nullable=False,
                server_default="daily",
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("user_memory_settings") as batch_op:
        batch_op.drop_column("check_in_frequency")
