"""Editing the last message: it and its reply are replaced by a new turn."""
import asyncio
from types import SimpleNamespace

from backend.memory.models import MemoryCandidate, MemorySensitivity, MemoryType
from backend.safety import SafetyLevel
from backend.schemas import ChatRequest, ChatResponse
from test_conversation_api import _setup, _teardown

import pytest
from fastapi import HTTPException


def patch_chat(main, monkeypatch, *, assessed=None):
    async def get_persona(_user_id, session=None):
        return {"values": {}, "onboarding_completed": True}

    async def get_avatar(_user_id, session=None):
        return {"source": "none"}

    async def get_profile(_user_id):
        return None

    async def respond(**kwargs):
        return ChatResponse(message=f"Reply to: {kwargs['user_message']}")

    monkeypatch.setattr(main.persona_repository, "get_by_user", get_persona)
    monkeypatch.setattr(main.avatar_repository, "get_by_user", get_avatar)
    monkeypatch.setattr(main.user_profile_repository, "get_by_user", get_profile)
    monkeypatch.setattr(main.chatbot_service, "respond", respond)
    if assessed is None:
        monkeypatch.setattr(main, "safety_service", None)
        return

    async def assess(**kwargs):
        assessed.append(kwargs["user_message"])
        return SimpleNamespace(
            level=SafetyLevel.NONE,
            category=None,
            bypass_normal_chat=False,
            permitted_gmmar_context=None,
            response_message=None,
        )

    async def analyze(**_):
        raise AssertionError("respond() is faked; the analysis is never used")

    monkeypatch.setattr(main, "safety_service", SimpleNamespace(assess=assess))
    monkeypatch.setattr(main.chatbot_service, "analyze_turn", analyze)


async def send(main, sessions, conversation_id, message, replaces=None):
    async with sessions() as session:
        return await main.chat(
            ChatRequest(conversation_id=conversation_id, message=message, replaces_message_id=replaces),
            user_id="user-a",
            session=session,
        )


async def contents(client, conversation_id):
    detail = (await client.get(f"/conversations/{conversation_id}")).json()
    return [(m["role"], m["content"]) for m in detail["messages"]]


def test_editing_replaces_the_last_message_and_its_reply(monkeypatch):
    async def run():
        main, engine, sessions, client, _current = await _setup(monkeypatch)
        assessed = []
        patch_chat(main, monkeypatch, assessed=assessed)
        try:
            conversation = (await client.post("/conversations", json={})).json()["id"]
            await send(main, sessions, conversation, "I like roses.")
            last = await send(main, sessions, conversation, "My sister visits on Mondys.")

            edited = await send(
                main, sessions, conversation, "My sister visits on Mondays.", replaces=last.user_message.id
            )
            assert edited.message == "Reply to: My sister visits on Mondays."
            assert await contents(client, conversation) == [
                ("user", "I like roses."),
                ("assistant", "Reply to: I like roses."),
                ("user", "My sister visits on Mondays."),
                ("assistant", "Reply to: My sister visits on Mondays."),
            ]
            # The edited text is a normal turn: it is safety-checked too.
            assert assessed[-1] == "My sister visits on Mondays."
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_no_title_is_made_from_messages_and_a_renamed_title_is_kept(monkeypatch):
    async def run():
        main, engine, sessions, client, _current = await _setup(monkeypatch)
        patch_chat(main, monkeypatch)
        try:
            conversation = (await client.post("/conversations", json={})).json()["id"]
            first = await send(main, sessions, conversation, "My sister visits every Mondy.")
            edited = await send(
                main, sessions, conversation, "My sister visits every Monday.", replaces=first.user_message.id
            )
            # The message text itself never becomes the title; a topic comes
            # only from the turn analysis (test_conversation_titles.py).
            assert first.conversation_title is None
            assert edited.conversation_title is None

            await client.patch(f"/conversations/{conversation}", json={"title": "Family visits"})
            again = await send(
                main, sessions, conversation, "My sister visits on Mondays.", replaces=edited.user_message.id
            )
            assert again.conversation_title == "Family visits"
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_only_the_latest_message_can_be_edited(monkeypatch):
    async def run():
        main, engine, sessions, client, _current = await _setup(monkeypatch)
        patch_chat(main, monkeypatch)
        try:
            conversation = (await client.post("/conversations", json={})).json()["id"]
            first = await send(main, sessions, conversation, "I like roses.")
            await send(main, sessions, conversation, "And tulips.")
            before = await contents(client, conversation)

            with pytest.raises(HTTPException) as error:
                await send(main, sessions, conversation, "I like lilies.", replaces=first.user_message.id)
            assert error.value.status_code == 409
            assert error.value.detail["code"] == "EDIT_NOT_LATEST"
            # Nothing changed, and the rejected text was not saved.
            assert await contents(client, conversation) == before
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_an_unanswered_memory_offer_from_the_edited_message_is_dropped(monkeypatch):
    async def run():
        main, engine, sessions, client, _current = await _setup(monkeypatch)
        patch_chat(main, monkeypatch)
        monkeypatch.setattr(main.memory_repository, "is_enabled", _memory_off)
        try:
            conversation = (await client.post("/conversations", json={})).json()["id"]
            last = await send(main, sessions, conversation, "I garden with Lily on Sundays.")
            async with sessions() as session, session.begin():
                await main.memory_repository.create_candidate(
                    session=session,
                    user_id="user-a",
                    conversation_id=conversation,
                    source_message_id=last.user_message.id,
                    candidate=MemoryCandidate(
                        memory_type=MemoryType.ROUTINE,
                        key="sunday_gardening",
                        value="Gardens with Lily on Sundays",
                        confidence=0.95,
                        sensitivity=MemorySensitivity.LOW,
                        explicitly_stated=True,
                        suitable_for_long_term_memory=True,
                    ),
                )

            await send(main, sessions, conversation, "I garden alone on Sundays.", replaces=last.user_message.id)
            async with sessions() as session, session.begin():
                assert await main.memory_repository.get_pending(session=session, user_id="user-a", limit=5) == []
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_the_offer_is_dropped_even_where_deleting_the_message_clears_its_link(monkeypatch):
    """PostgreSQL enforces user_memories.source_message_id ON DELETE SET NULL:
    deleting the edited message cleared the offer's link to it, the lookup by
    message found nothing, and the old offer came back with the edited turn's
    reply ("Enjoys gardening in the morning" under "I prefer short answers").
    SQLite does the same with foreign keys on."""

    async def run():
        main, engine, sessions, client, _current = await _setup(monkeypatch)
        patch_chat(main, monkeypatch)
        try:
            conversation = (await client.post("/conversations", json={})).json()["id"]
            first = await send(main, sessions, conversation, "I love gardening in the morning.")
            async with sessions() as session, session.begin():
                await main.memory_repository.create_candidate(
                    session=session,
                    user_id="user-a",
                    conversation_id=conversation,
                    source_message_id=first.user_message.id,
                    candidate=MemoryCandidate(
                        memory_type=MemoryType.ROUTINE,
                        key="morning_gardening",
                        value="Enjoys gardening in the morning",
                        confidence=0.95,
                        sensitivity=MemorySensitivity.LOW,
                        explicitly_stated=True,
                        suitable_for_long_term_memory=True,
                    ),
                )
            async with engine.connect() as connection:
                raw = await connection.get_raw_connection()
                await raw.driver_connection.execute("PRAGMA foreign_keys = ON")

            edited = await send(
                main, sessions, conversation, "I prefer short answers.", replaces=first.user_message.id
            )
            assert edited.memory_candidates == []
            async with sessions() as session, session.begin():
                assert await main.memory_repository.get_pending(session=session, user_id="user-a", limit=5) == []
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_a_summary_that_covered_the_edited_turn_starts_over(monkeypatch):
    async def run():
        main, engine, sessions, client, _current = await _setup(monkeypatch)
        patch_chat(main, monkeypatch)
        monkeypatch.setattr(main.memory_repository, "is_enabled", _memory_off)
        try:
            conversation = (await client.post("/conversations", json={})).json()["id"]
            await send(main, sessions, conversation, "I like roses.")
            last = await send(main, sessions, conversation, "My sister visits on Mondys.")
            async with sessions() as session, session.begin():
                await main.conversation_summary_repository.save(
                    session=session,
                    user_id="user-a",
                    conversation_id=conversation,
                    summary="Roses; sister visits on Mondys.",
                    covered_message_count=4,
                    last_message_id=None,
                )

            await send(main, sessions, conversation, "My sister visits on Mondays.", replaces=last.user_message.id)
            async with sessions() as session, session.begin():
                assert await main.conversation_summary_repository.get(
                    session=session, user_id="user-a", conversation_id=conversation
                ) is None
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


async def _memory_off(**_):
    return False
