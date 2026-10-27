"""Mood tracking setting: lets users stop the per-turn mood record.

Revision ID: 20261025_14
Revises: 20261025_13
"""

import sqlalchemy as sa
from alembic import op


revision = "20261025_14"
down_revision = "20261025_13"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Batch mode: plain ALTERs on PostgreSQL, a table copy on SQLite.
    # Mood was already recorded for everyone, so existing users stay on.
    with op.batch_alter_table("user_memory_settings") as batch_op:
        batch_op.add_column(
            sa.Column(
                "mood_tracking_enabled",
                sa.Boolean(),
                nullable=False,
                server_default=sa.true(),
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("user_memory_settings") as batch_op:
        batch_op.drop_column("mood_tracking_enabled")
