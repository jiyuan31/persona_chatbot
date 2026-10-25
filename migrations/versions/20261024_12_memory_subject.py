"""Memory subject: memories about the user or the person they care for.

Revision ID: 20261024_12
Revises: 20261019_11
"""

import sqlalchemy as sa
from alembic import op


revision = "20261024_12"
down_revision = "20261019_11"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Batch mode: plain ALTERs on PostgreSQL, a table copy on SQLite.
    # Existing memories are all about the user.
    with op.batch_alter_table("user_memories") as batch_op:
        batch_op.add_column(
            sa.Column(
                "subject",
                sa.String(length=20),
                nullable=False,
                server_default="self",
            )
        )
        batch_op.create_check_constraint(
            op.f("ck_user_memories_valid_memory_subject"),
            "subject IN ('self', 'care_recipient')",
        )


def downgrade() -> None:
    with op.batch_alter_table("user_memories") as batch_op:
        batch_op.drop_constraint(
            op.f("ck_user_memories_valid_memory_subject"),
            type_="check",
        )
        batch_op.drop_column("subject")
