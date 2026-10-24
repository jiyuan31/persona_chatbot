import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

from sqlalchemy import func, select

from backend.database.models import (
    Conversation,
    ConversationSummary,
    Message,
    SafetyEvent,
    UserMemory,
)
from backend.memory.models import (
    MemoryCandidate,
    MemoryExtractionResult,
    MemorySensitivity,
    MemoryType,
)
from backend.safety.models import SafetyCategory, SafetyLevel
from backend.schemas import ChatRequest, ChatResponse
from test_conversation_api import _setup, _teardown


async def _count(sessions, model, *where):
    async with sessions() as session:
        return await session.scalar(select(func.count()).select_from(model).where(*where))


def test_private_session_is_hidden_and_purged_on_end(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            saved = (await client.post("/conversations", json={})).json()
            private = await client.post("/conversations", json={"privacy_mode": "ephemeral"})
            assert private.status_code == 201
            body = private.json()
            assert body["privacy_mode"] == "ephemeral"
            assert body["expires_at"] is not None
            assert saved["privacy_mode"] == "saved" and saved["expires_at"] is None

            # Never in history, but it can still be opened while it lasts.
            listing = (await client.get("/conversations")).json()["conversations"]
            assert [c["id"] for c in listing] == [saved["id"]]
            assert (await client.get(f"/conversations/{body['id']}")).status_code == 200

            # Private sessions cannot be archived (that would keep them).
            archived = await client.patch(
                f"/conversations/{body['id']}", json={"status": "archived"}
            )
            assert archived.status_code == 409
            assert archived.json()["detail"]["code"] == "PRIVATE_SESSION"

            async with sessions() as session:
                async with session.begin():
                    await main.conversation_repository.append(
                        session=session,
                        user_id="user-a",
                        conversation_id=body["id"],
                        role="user",
                        content="private words",
                    )
                    session.add(
                        SafetyEvent(
                            id=uuid4(),
                            user_id="user-a",
                            conversation_id=body["id"],
                            level="caution",
                            category="other",
                            source="rules",
                            rule_ids=["r1"],
                            needs_human_review=False,
                            created_at=datetime.now(UTC),
                        )
                    )

            # Ending it deletes it for real, not a soft delete.
            assert (await client.delete(f"/conversations/{body['id']}")).status_code == 204
            assert await _count(sessions, Conversation, Conversation.id == body["id"]) == 0
            assert await _count(sessions, Message, Message.conversation_id == body["id"]) == 0
            # The safety record (no message text) is kept, detached.
            assert await _count(sessions, SafetyEvent, SafetyEvent.conversation_id.is_(None)) == 1
            assert (await client.get(f"/conversations/{body['id']}")).status_code == 404

            # Saved conversations keep the existing soft delete.
            assert (await client.delete(f"/conversations/{saved['id']}")).status_code == 204
            assert await _count(sessions, Conversation, Conversation.id == saved["id"]) == 1
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_expired_private_session_disappears_and_is_swept(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            private = (
                await client.post("/conversations", json={"privacy_mode": "ephemeral"})
            ).json()
            async with sessions() as session:
                async with session.begin():
                    row = await session.get(Conversation, private["id"])
                    row.expires_at = datetime.now(UTC) - timedelta(minutes=1)

            # Hidden as soon as it expires, even before the sweep runs.
            assert (await client.get(f"/conversations/{private['id']}")).status_code == 404

            async with sessions() as session:
                async with session.begin():
                    expired = await main.conversation_repository.purge_expired_private(
                        session=session
                    )
            assert expired == [("user-a", private["id"])]
            assert await _count(sessions, Conversation, Conversation.id == private["id"]) == 0
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_private_chat_skips_memory_and_summaries_but_keeps_safety(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        calls = {"respond": [], "extract": 0, "summarize": 0, "safety": 0}

        async def get_persona(_user_id, session=None):
            return {"values": {}, "onboarding_completed": True}

        async def get_avatar(_user_id, session=None):
            return {"source": "none"}

        async def get_profile(_user_id):
            return None

        async def respond(**kwargs):
            calls["respond"].append(kwargs)
            return ChatResponse(message="Reply.")

        async def extract(**kwargs):
            calls["extract"] += 1
            return MemoryExtractionResult(
                candidates=[
                    MemoryCandidate(
                        memory_type=MemoryType.INTEREST,
                        key="hobby",
                        value="Likes gardening",
                        confidence=0.95,
                        sensitivity=MemorySensitivity.LOW,
                        explicitly_stated=True,
                        suitable_for_long_term_memory=True,
                    )
                ]
            )

        async def summarize(**kwargs):
            calls["summarize"] += 1
            return SimpleNamespace(summary="summary")

        async def assess(**kwargs):
            calls["safety"] += 1
            return SimpleNamespace(
                level=SafetyLevel.NONE,
                category=SafetyCategory.NONE,
                bypass_normal_chat=False,
                permitted_gmmar_context=None,
            )

        monkeypatch.setattr(main.persona_repository, "get_by_user", get_persona)
        monkeypatch.setattr(main.avatar_repository, "get_by_user", get_avatar)
        monkeypatch.setattr(main.user_profile_repository, "get_by_user", get_profile)
        monkeypatch.setattr(main.chatbot_service, "respond", respond)
        monkeypatch.setattr(main.memory_extractor, "extract", extract)
        monkeypatch.setattr(main.conversation_summarizer, "summarize", summarize)
        monkeypatch.setattr(main, "safety_service", SimpleNamespace(assess=assess))
        try:
            # A confirmed memory exists from earlier saved conversations.
            async with sessions() as session:
                async with session.begin():
                    await main.conversation_repository.ensure_user(
                        session=session, user_id="user-a"
                    )
                    session.add(
                        UserMemory(
                            user_id="user-a",
                            memory_type="interest",
                            key="music",
                            value="Enjoys classical music",
                            status="active",
                            confidence=0.9,
                            sensitivity="low",
                            source_type="user_confirmed",
                        )
                    )

            private = (
                await client.post("/conversations", json={"privacy_mode": "ephemeral"})
            ).json()
            first_expiry = private["expires_at"]
            async with sessions() as session:
                for turn in range(10):  # 20 messages: past the summary interval
                    await main.chat(
                        ChatRequest(
                            conversation_id=private["id"],
                            message=f"I love gardening and music, turn {turn}",
                        ),
                        user_id="user-a",
                        session=session,
                    )

            assert calls["safety"] == 10  # safety checks still run
            assert calls["extract"] == 0  # no memory extraction
            assert calls["summarize"] == 0  # no summary
            contexts = [
                entry["type"]
                for call in calls["respond"]
                for entry in call["approved_context"]
            ]
            assert "confirmed_user_memories" not in contexts  # no personalization
            assert "conversation_summary" not in contexts
            # The model is told not to promise it will remember anything.
            assert contexts.count("session_privacy") == 10
            assert await _count(
                sessions, UserMemory, UserMemory.status == "pending"
            ) == 0
            assert await _count(
                sessions,
                ConversationSummary,
                ConversationSummary.conversation_id == private["id"],
            ) == 0
            # The retention clock restarts with every message.
            async with sessions() as session:
                row = await session.get(Conversation, private["id"])
                assert row.expires_at.isoformat() >= first_expiry.rstrip("Z")
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())
