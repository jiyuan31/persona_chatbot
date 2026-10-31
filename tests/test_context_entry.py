"""A new conversation can start from a saved Journal summary, by the user's
choice: the summary is given to the model as background until they stop it."""

import asyncio
from datetime import UTC, datetime
from uuid import uuid4

from backend.database.models import JournalEntry
from backend.schemas import ChatRequest, ChatResponse
from test_conversation_api import _setup, _teardown

SUMMARY = "You asked how to help your mother sleep. The assistant suggested a calm routine."


async def add_entry(sessions, *, user_id="user-a", summary=SUMMARY):
    entry_id = str(uuid4())
    async with sessions() as session:
        async with session.begin():
            session.add(
                JournalEntry(
                    id=entry_id,
                    user_id=user_id,
                    conversation_id=None,
                    kind="summary",
                    title="Bedtime routines",
                    summary=summary,
                    transcript=None,
                    created_at=datetime.now(UTC),
                )
            )
    return entry_id


def chosen_context(call):
    return [c for c in call["approved_context"] if c["type"] == "earlier_summary_chosen_by_user"]


def test_a_chosen_summary_is_background_until_the_user_stops_it(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        calls = []

        async def get_persona(_user_id, session=None):
            return {"values": {}, "onboarding_completed": True}

        async def get_avatar(_user_id, session=None):
            return {"source": "none"}

        async def get_profile(_user_id):
            return None

        async def respond(**kwargs):
            calls.append(kwargs)
            return ChatResponse(message="I remember you mentioned bedtime.")

        monkeypatch.setattr(main.persona_repository, "get_by_user", get_persona)
        monkeypatch.setattr(main.avatar_repository, "get_by_user", get_avatar)
        monkeypatch.setattr(main.user_profile_repository, "get_by_user", get_profile)
        monkeypatch.setattr(main.chatbot_service, "respond", respond)
        monkeypatch.setattr(main, "safety_service", None)
        try:
            entry_id = await add_entry(sessions)
            created = await client.post(
                "/conversations",
                json={"session_type": "journal", "privacy_mode": "ephemeral", "context_entry_id": entry_id},
            )
            assert created.status_code == 201
            conversation = created.json()["id"]
            assert created.json()["context_entry"] == {"id": entry_id, "title": "Bedtime routines"}

            async def say(text):
                async with sessions() as session:
                    await main.chat(
                        ChatRequest(conversation_id=conversation, message=text),
                        user_id="user-a",
                        session=session,
                    )

            await say("It went a bit better last night.")
            assert [c["content"] for c in chosen_context(calls[-1])] == [SUMMARY]

            stopped = await client.patch(f"/conversations/{conversation}", json={"clear_context": True})
            assert stopped.status_code == 200
            assert stopped.json()["context_entry"] is None
            await say("And tonight?")
            assert chosen_context(calls[-1]) == []
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_only_the_users_own_saved_summary_can_be_used(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            theirs = await add_entry(sessions, user_id="user-b")
            no_summary = await add_entry(sessions, summary=None)
            for entry_id in (theirs, no_summary, "missing"):
                response = await client.post("/conversations", json={"context_entry_id": entry_id})
                assert response.status_code == 404, entry_id
                assert response.json()["detail"]["code"] == "JOURNAL_ENTRY_NOT_FOUND"
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_deleting_the_entry_stops_its_use(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            entry_id = await add_entry(sessions)
            conversation = (
                await client.post("/conversations", json={"context_entry_id": entry_id})
            ).json()["id"]
            assert (await client.get(f"/conversations/{conversation}")).json()["context_entry"]["id"] == entry_id

            assert (await client.delete(f"/users/me/summaries/{entry_id}")).status_code == 204
            assert (await client.get(f"/conversations/{conversation}")).json()["context_entry"] is None
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())
