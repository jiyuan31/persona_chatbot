""""Remember something from today", after Pause here: facts from what the user
wrote since the last offer in the conversation, never offered twice; only the
ticked ones are kept; never in private conversations or reflections."""

import asyncio

from sqlalchemy import select

from backend.database.models import Conversation, UserMemory
from backend.memory.models import MemoryCandidate, MemoryExtractionResult, MemorySensitivity, MemoryType
from test_conversation_api import _setup, _teardown


def candidate(value, key, memory_type=MemoryType.INTEREST, **extra):
    return MemoryCandidate(
        memory_type=memory_type,
        key=key,
        value=value,
        confidence=0.95,
        sensitivity=MemorySensitivity.LOW,
        explicitly_stated=True,
        suitable_for_long_term_memory=True,
        **extra,
    )


def fake_extractor(main, monkeypatch, candidates, seen):
    async def extract(**kwargs):
        seen.append(kwargs)
        return MemoryExtractionResult(candidates=candidates)

    monkeypatch.setattr(main.memory_extractor, "extract", extract)


async def start(client, **body):
    payload = {"session_type": "talk", "privacy_mode": "saved", **body}
    return (await client.post("/conversations", json=payload)).json()["id"]


async def write(main, sessions, conversation, *messages):
    async with sessions() as session:
        async with session.begin():
            for role, content, *meta in messages:
                await main.conversation_repository.append(
                    session=session,
                    user_id="user-a",
                    conversation_id=conversation,
                    role=role,
                    content=content,
                    metadata=meta[0] if meta else None,
                )


def test_offers_only_what_is_new_since_the_last_offer(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        seen = []
        fake_extractor(
            main,
            monkeypatch,
            [candidate("Granddaughter visits on Sunday", "visit", MemoryType.TEMPORARY_CONTEXT, expires_in_days=5)],
            seen,
        )
        try:
            conversation = await start(client)
            await write(
                main,
                sessions,
                conversation,
                ("user", "Lily is coming on Sunday."),
                ("assistant", "How lovely."),
                ("user", "Pause here", {"interaction": "pause"}),
                ("assistant", "Take care."),
            )
            url = f"/conversations/{conversation}/memory-suggestions?local_today=2026-12-08"
            first = (await client.post(url)).json()
            assert [s["value"] for s in first["suggestions"]] == ["Granddaughter visits on Sunday"]
            assert first["nothing_new"] is False
            # Only the user's own words, not the reply-control press.
            assert seen[-1]["user_message"] == "Lily is coming on Sunday."
            assert seen[-1]["from_today"] == {"local_today": "2026-12-08"}
            async with sessions() as session:
                assert (await session.scalars(select(UserMemory))).all() == []  # offered, not kept

            # Coming back without writing anything: nothing is looked at again.
            again = (await client.post(url)).json()
            assert again == {"suggestions": [], "nothing_new": True}
            assert len(seen) == 1

            # Carrying on later: only the new part.
            await write(main, sessions, conversation, ("user", "I've started painting with watercolours."))
            await client.post(url)
            assert seen[-1]["user_message"] == "I've started painting with watercolours."
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_kept_declined_and_ticked(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        seen = []
        fake_extractor(main, monkeypatch, [candidate("Loves baking scones", "baking"), candidate("Enjoys birdwatching", "birds")], seen)
        try:
            conversation = await start(client)
            await write(main, sessions, conversation, ("user", "I love baking scones and watching birds."))
            async with sessions() as session:
                async with session.begin():
                    session.add(
                        UserMemory(
                            user_id="user-a",
                            memory_type="interest",
                            key="birds",
                            value="Enjoys birdwatching",
                            status="rejected",
                            confidence=0.9,
                            sensitivity="low",
                            subject="self",
                            source_type="model_extracted",
                        )
                    )
            suggestions = (await client.post(f"/conversations/{conversation}/memory-suggestions")).json()["suggestions"]
            # Turned down when it was offered in the chat: not offered again.
            assert [s["value"] for s in suggestions] == ["Loves baking scones"]

            kept = await client.post(f"/conversations/{conversation}/memories", json={"memories": [suggestions[0]]})
            assert kept.status_code == 200, kept.text
            assert [m["value"] for m in kept.json()["saved"]] == ["Loves baking scones"]
            async with sessions() as session:
                row = (await session.scalars(select(UserMemory).where(UserMemory.key == "baking"))).one()
                assert (row.status, row.source_type, row.source_conversation_id) == ("active", "end_of_conversation", conversation)
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_never_in_private_conversations_reflections_or_with_memory_off(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        seen = []
        fake_extractor(main, monkeypatch, [candidate("Loves baking scones", "baking")], seen)
        try:
            for body in ({"privacy_mode": "ephemeral"}, {"session_type": "journal"}):
                conversation = await start(client, **body)
                await write(main, sessions, conversation, ("user", "I love baking."))
                response = await client.post(f"/conversations/{conversation}/memory-suggestions")
                assert response.status_code == 409, body
                assert response.json()["detail"]["code"] == "MEMORY_NOT_USED_HERE"
                keep = await client.post(
                    f"/conversations/{conversation}/memories",
                    json={"memories": [{"key": "baking", "memory_type": "interest", "value": "Loves baking"}]},
                )
                assert keep.status_code == 409

            saved = await start(client)
            await write(main, sessions, saved, ("user", "I love baking."))

            async def memory_off(**_kwargs):
                return False

            monkeypatch.setattr(main.memory_repository, "is_enabled", memory_off)
            off = await client.post(f"/conversations/{saved}/memory-suggestions")
            assert off.status_code == 409 and off.json()["detail"]["code"] == "MEMORY_OFF"
            assert seen == []
            assert (await client.post("/conversations/someone-elses/memory-suggestions")).status_code == 404
            async with sessions() as session:
                assert (await session.get(Conversation, saved)).memory_review_through is None
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_migration_adds_and_removes_the_marker():
    import importlib.util
    from pathlib import Path

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import create_engine, inspect

    path = Path(__file__).resolve().parents[1] / "migrations" / "versions" / "20261208_36_memory_review_through.py"
    spec = importlib.util.spec_from_file_location("memory_review_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE conversations (id VARCHAR(100) PRIMARY KEY)")
        columns = lambda: {c["name"] for c in inspect(connection).get_columns("conversations")}
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
        assert "memory_review_through" in columns()
        with Operations.context(MigrationContext.configure(connection)):
            migration.downgrade()
        assert "memory_review_through" not in columns()
