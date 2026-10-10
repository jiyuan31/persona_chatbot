"""Add persistent conversation memory layers.

Revision ID: 20261010_01
Revises:
"""

from alembic import op

from backend.database.base import Base
from backend.database import models as _models  # noqa: F401


revision = "20261010_01"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    Base.metadata.create_all(bind=op.get_bind(), checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    for table_name in (
        "conversation_summaries",
        "user_memories",
        "user_memory_settings",
    ):
        table = Base.metadata.tables[table_name]
        table.drop(bind=bind, checkfirst=True)
