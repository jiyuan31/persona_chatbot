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
    later_revision_tables = {
        "knowledge_resources",
        "knowledge_chunks",
        "activities",
        "activity_media",
        "activity_interactions",
        "game_sessions",
        "user_accessibility_preferences",
        "auth_sessions",
        "auth_rate_limits",
        "external_identities",
        "login_flows",
    }
    tables = [
        table
        for table in Base.metadata.sorted_tables
        if table.name not in later_revision_tables
    ]
    Base.metadata.create_all(
        bind=op.get_bind(),
        tables=tables,
        checkfirst=True,
    )


def downgrade() -> None:
    bind = op.get_bind()
    for table_name in (
        "conversation_summaries",
        "user_memories",
        "user_memory_settings",
    ):
        table = Base.metadata.tables[table_name]
        table.drop(bind=bind, checkfirst=True)
