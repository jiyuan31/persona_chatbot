"""Migration 20261029_19: archiving left the interface; archived conversations come back."""
import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, text


def load_migration():
    path = (
        Path(__file__).resolve().parents[1]
        / "migrations"
        / "versions"
        / "20261029_19_restore_archived_conversations.py"
    )
    spec = importlib.util.spec_from_file_location("restore_archived_migration", path)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration


def test_archived_conversations_return_to_the_list_in_place():
    migration = load_migration()
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE conversations (id TEXT PRIMARY KEY, status TEXT, last_message_at TEXT)"
        )
        connection.exec_driver_sql(
            "INSERT INTO conversations VALUES ('old', 'archived', '2026-01-01'),"
            " ('new', 'active', '2026-10-01'), ('done', 'completed', '2026-05-01')"
        )

        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()

        rows = connection.execute(
            text("SELECT id, status, last_message_at FROM conversations ORDER BY id")
        ).all()
    assert rows == [
        ("done", "completed", "2026-05-01"),
        ("new", "active", "2026-10-01"),
        # Active again, and still in its place by date.
        ("old", "active", "2026-01-01"),
    ]
