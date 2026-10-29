"""Conversation titles are never made from message text."""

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
        / "20261027_15_neutral_conversation_titles.py"
    )
    spec = importlib.util.spec_from_file_location("neutral_titles_migration", path)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration


LONG_MESSAGE = (
    "My mom has dementia and lately she keeps getting up at 3am and "
    "trying to leave the house."
)


def test_migration_clears_automatic_titles_and_keeps_renamed_ones():
    migration = load_migration()
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE conversations (id VARCHAR(100) PRIMARY KEY, title VARCHAR(200))"
        )
        connection.exec_driver_sql(
            "CREATE TABLE messages (id VARCHAR(36) PRIMARY KEY, conversation_id VARCHAR(100),"
            " role VARCHAR(20), content TEXT, created_at DATETIME)"
        )
        conversations = {
            # A long first message, cut the old way.
            "automatic-long": migration.automatic_title(LONG_MESSAGE),
            # A short one, used as is (extra spaces collapsed).
            "automatic-short": "I slept badly",
            "renamed": "Family visits",
            "untitled": None,
            # A title but no user message (for example only the greeting).
            "no-messages": "Weekend plans",
        }
        for conversation_id, title in conversations.items():
            connection.execute(
                text("INSERT INTO conversations (id, title) VALUES (:id, :title)"),
                {"id": conversation_id, "title": title},
            )
        messages = [
            ("1", "automatic-long", "assistant", "Hello, how are you?", "2026-10-27 10:00"),
            ("2", "automatic-long", "user", LONG_MESSAGE, "2026-10-27 10:01"),
            ("3", "automatic-long", "user", "She was up again last night.", "2026-10-27 10:05"),
            ("4", "automatic-short", "user", "I  slept   badly", "2026-10-27 11:00"),
            ("5", "renamed", "user", "My sister visits every Monday.", "2026-10-27 12:00"),
        ]
        for message in messages:
            connection.execute(
                text(
                    "INSERT INTO messages (id, conversation_id, role, content, created_at)"
                    " VALUES (:id, :conversation_id, :role, :content, :created_at)"
                ),
                dict(zip(("id", "conversation_id", "role", "content", "created_at"), message)),
            )

        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()

        titles = dict(connection.execute(text("SELECT id, title FROM conversations")).all())
    engine.dispose()

    assert migration.automatic_title(LONG_MESSAGE).endswith("…")
    assert titles == {
        "automatic-long": None,
        "automatic-short": None,
        "renamed": "Family visits",
        "untitled": None,
        "no-messages": "Weekend plans",
    }
