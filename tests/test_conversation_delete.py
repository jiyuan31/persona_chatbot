"""Deleting a saved conversation removes it permanently ("This cannot be undone")."""

import asyncio
import importlib.util
from pathlib import Path
from uuid import UUID, uuid4

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, func, select, text

from backend.database.models import (
    Conversation,
    ConversationStateRecord,
    ConversationSummary,
    Message,
    UserMemory,
)
from test_conversation_api import _setup, _teardown


async def _count(sessions, model, *where):
    async with sessions() as session:
        return await session.scalar(select(func.count()).select_from(model).where(*where))


def memory(conversation_id, message_id, *, key, status):
    return UserMemory(
        user_id="user-a",
        memory_type="interest",
        key=key,
        value=f"Value for {key}",
        status=status,
        confidence=0.9,
        sensitivity="low",
        source_type="user_confirmed",
        source_conversation_id=conversation_id,
        source_message_id=message_id,
    )


def test_deleting_a_saved_conversation_removes_it_and_keeps_confirmed_memories(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            saved = (await client.post("/conversations", json={})).json()["id"]
            other = (await client.post("/conversations", json={})).json()["id"]
            async with sessions() as session:
                async with session.begin():
                    message = await main.conversation_repository.append(
                        session=session,
                        user_id="user-a",
                        conversation_id=saved,
                        role="user",
                        content="My mom has dementia and keeps getting up at night.",
                    )
                    await main.conversation_repository.append(
                        session=session,
                        user_id="user-a",
                        conversation_id=other,
                        role="user",
                        content="I went for a walk.",
                    )
                    message_id = UUID(str(message["id"]))
                    session.add_all([
                        ConversationSummary(
                            id=uuid4(),
                            conversation_id=saved,
                            user_id="user-a",
                            summary="The user's mother has dementia.",
                            covered_message_count=1,
                            summary_metadata={},
                        ),
                        ConversationStateRecord(
                            conversation_id=saved,
                            user_id="user-a",
                            state={"support_mentioned": True},
                            version=1,
                        ),
                        memory(saved, message_id, key="confirmed", status="active"),
                        memory(saved, message_id, key="unanswered", status="pending"),
                    ])

            # Someone else cannot delete it.
            current["user"] = "user-b"
            assert (await client.delete(f"/conversations/{saved}")).status_code == 404
            current["user"] = "user-a"

            assert (await client.delete(f"/conversations/{saved}")).status_code == 204

            assert await _count(sessions, Conversation, Conversation.id == saved) == 0
            assert await _count(sessions, Message, Message.conversation_id == saved) == 0
            assert await _count(
                sessions, ConversationSummary, ConversationSummary.conversation_id == saved
            ) == 0
            assert await _count(
                sessions, ConversationStateRecord, ConversationStateRecord.conversation_id == saved
            ) == 0
            # The memory the user confirmed is kept, no longer pointing at
            # the deleted messages; the unanswered offer is gone.
            async with sessions() as session:
                memories = (await session.execute(select(UserMemory))).scalars().all()
            assert [(m.key, m.source_conversation_id, m.source_message_id) for m in memories] == [
                ("confirmed", None, None)
            ]
            # Other conversations are untouched.
            assert await _count(sessions, Message, Message.conversation_id == other) == 1
            assert (await client.get(f"/conversations/{saved}")).status_code == 404
            assert (await client.delete(f"/conversations/{saved}")).status_code == 404
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def load_purge_migration():
    path = (
        Path(__file__).resolve().parents[1]
        / "migrations"
        / "versions"
        / "20261027_16_purge_deleted_conversations.py"
    )
    spec = importlib.util.spec_from_file_location("purge_deleted_migration", path)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration


def test_migration_purges_conversations_that_were_soft_deleted():
    migration = load_purge_migration()
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        for statement in (
            "CREATE TABLE conversations (id TEXT PRIMARY KEY, status TEXT)",
            "CREATE TABLE messages (id TEXT PRIMARY KEY, conversation_id TEXT, content TEXT)",
            "CREATE TABLE conversation_summaries (id TEXT PRIMARY KEY, conversation_id TEXT)",
            "CREATE TABLE conversation_states (conversation_id TEXT PRIMARY KEY)",
            "CREATE TABLE game_sessions (id TEXT PRIMARY KEY, conversation_id TEXT)",
            "CREATE TABLE activity_interactions (id TEXT PRIMARY KEY, conversation_id TEXT)",
            "CREATE TABLE user_memories (id TEXT PRIMARY KEY, status TEXT,"
            " source_conversation_id TEXT, source_message_id TEXT)",
            "CREATE TABLE journal_entries (id TEXT PRIMARY KEY, conversation_id TEXT)",
            "CREATE TABLE safety_events (id TEXT PRIMARY KEY, conversation_id TEXT)",
            "INSERT INTO conversations VALUES ('gone', 'deleted'), ('kept', 'active'),"
            " ('shelved', 'archived')",
            "INSERT INTO messages VALUES ('m1', 'gone', 'My mom has dementia'),"
            " ('m2', 'kept', 'Hello'), ('m3', 'shelved', 'Old chat')",
            "INSERT INTO conversation_summaries VALUES ('s1', 'gone'), ('s2', 'kept')",
            "INSERT INTO conversation_states VALUES ('gone'), ('kept')",
            "INSERT INTO game_sessions VALUES ('g1', 'gone')",
            "INSERT INTO activity_interactions VALUES ('a1', 'gone')",
            "INSERT INTO user_memories VALUES ('confirmed', 'active', 'gone', 'm1'),"
            " ('unanswered', 'pending', 'gone', 'm1'), ('elsewhere', 'pending', 'kept', 'm2')",
            "INSERT INTO journal_entries VALUES ('j1', 'gone')",
            "INSERT INTO safety_events VALUES ('e1', 'gone'), ('e2', 'kept')",
        ):
            connection.exec_driver_sql(statement)

        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()

        rows = lambda sql: connection.execute(text(sql)).all()
        assert rows("SELECT id FROM conversations ORDER BY id") == [("kept",), ("shelved",)]
        assert rows("SELECT id FROM messages ORDER BY id") == [("m2",), ("m3",)]
        assert rows("SELECT id FROM conversation_summaries") == [("s2",)]
        assert rows("SELECT conversation_id FROM conversation_states") == [("kept",)]
        assert rows("SELECT id FROM game_sessions") == []
        assert rows("SELECT id FROM activity_interactions") == []
        assert rows("SELECT id, source_conversation_id, source_message_id FROM user_memories ORDER BY id") == [
            ("confirmed", None, None),
            ("elsewhere", "kept", "m2"),
        ]
        assert rows("SELECT conversation_id FROM journal_entries") == [(None,)]
        assert rows("SELECT id, conversation_id FROM safety_events ORDER BY id") == [
            ("e1", None),
            ("e2", "kept"),
        ]
    engine.dispose()
