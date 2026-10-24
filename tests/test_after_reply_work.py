"""/chat speed: what the reply no longer waits for.

- Memory extraction and the conversation summary run after the reply is
  sent; a memory offer found that way is shown with the next reply.
- The safety check and the turn analysis run at the same time, and a
  message the safety check stops never uses the analysis.
"""
import asyncio
from types import SimpleNamespace

import pytest

from backend.gmmar.models import TurnAnalysis, UserIntent
from backend.memory.models import (
    ConversationSummaryResult,
    MemoryCandidate,
    MemoryExtractionResult,
    MemorySensitivity,
    MemoryType,
)
from backend.safety import SAFETY_RESOURCES_BY_REGION, SafetyLevel, SafetyService
from backend.schemas import ChatRequest, ChatResponse
from test_conversation_api import _setup, _teardown

GARDEN = MemoryCandidate(
    memory_type=MemoryType.ROUTINE,
    key="sunday_gardening",
    value="Gardens with granddaughter Lily on Sundays",
    confidence=0.95,
    sensitivity=MemorySensitivity.LOW,
    explicitly_stated=True,
    suitable_for_long_term_memory=True,
)


def patch_onboarded_user(main, monkeypatch):
    async def get_persona(_user_id, session=None):
        return {"values": {}, "onboarding_completed": True}

    async def get_avatar(_user_id, session=None):
        return {"source": "none"}

    async def get_profile(_user_id):
        return None

    monkeypatch.setattr(main.persona_repository, "get_by_user", get_persona)
    monkeypatch.setattr(main.avatar_repository, "get_by_user", get_avatar)
    monkeypatch.setattr(main.user_profile_repository, "get_by_user", get_profile)


async def send(main, sessions, conversation_id, message):
    async with sessions() as session:
        return await main.chat(
            ChatRequest(conversation_id=conversation_id, message=message),
            user_id="user-a",
            session=session,
        )


# --- after the reply ------------------------------------------------------------------

@pytest.mark.background_work
def test_reply_does_not_wait_for_memory_extraction(monkeypatch):
    async def run():
        main, engine, sessions, client, _current = await _setup(monkeypatch)
        patch_onboarded_user(main, monkeypatch)
        release = asyncio.Event()
        extracted = []

        async def respond(**_):
            return ChatResponse(message="That sounds lovely.")

        async def extract(**kwargs):
            await release.wait()  # a slow model
            extracted.append(kwargs["user_message"])
            if "Lily" not in kwargs["user_message"]:
                return MemoryExtractionResult()
            return MemoryExtractionResult(candidates=[GARDEN])

        monkeypatch.setattr(main.chatbot_service, "respond", respond)
        monkeypatch.setattr(main.memory_extractor, "extract", extract)
        monkeypatch.setattr(main, "safety_service", None)
        try:
            conversation = (await client.post("/conversations", json={})).json()["id"]
            first = await asyncio.wait_for(
                send(main, sessions, conversation, "Lily and I garden on Sundays."),
                timeout=5,
            )
            # The reply came back while extraction was still waiting.
            assert first.message == "That sounds lovely."
            assert first.memory_candidates == []
            assert extracted == []

            release.set()
            await main.wait_for_background_work()
            assert extracted == ["Lily and I garden on Sundays."]

            # The offer it found comes with the next reply.
            second = await send(main, sessions, conversation, "We planted tomatoes.")
            assert [c.value for c in second.memory_candidates] == [GARDEN.value]
            await main.wait_for_background_work()
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


@pytest.mark.background_work
def test_reply_does_not_wait_for_the_conversation_summary(monkeypatch):
    async def run():
        main, engine, sessions, client, _current = await _setup(monkeypatch)
        patch_onboarded_user(main, monkeypatch)
        release = asyncio.Event()

        async def respond(**_):
            return ChatResponse(message="That sounds lovely.")

        async def summarize(*, previous_summary, messages):
            await release.wait()
            return ConversationSummaryResult(summary=f"{len(messages)} messages about the garden.")

        monkeypatch.setattr(main.chatbot_service, "respond", respond)
        monkeypatch.setattr(main.conversation_summarizer, "summarize", summarize)
        monkeypatch.setattr(main, "safety_service", None)
        monkeypatch.setattr(main.memory_repository, "is_enabled", _memory_off)
        try:
            conversation = (await client.post("/conversations", json={})).json()["id"]
            # 14 earlier messages + this turn's 2 reach the summary interval (16).
            async with sessions() as session, session.begin():
                for index in range(14):
                    await main.conversation_repository.append(
                        session=session,
                        user_id="user-a",
                        conversation_id=conversation,
                        role="user" if index % 2 == 0 else "assistant",
                        content=f"message {index}",
                    )
            reply = await asyncio.wait_for(send(main, sessions, conversation, "Back to the garden."), timeout=5)
            assert reply.message == "That sounds lovely."
            async with sessions() as session, session.begin():
                assert await main.conversation_summary_repository.get(
                    session=session, user_id="user-a", conversation_id=conversation
                ) is None

            release.set()
            await main.wait_for_background_work()
            async with sessions() as session, session.begin():
                saved = await main.conversation_summary_repository.get(
                    session=session, user_id="user-a", conversation_id=conversation
                )
            assert saved["summary"] == "16 messages about the garden."
            assert saved["covered_message_count"] == 16
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


async def _memory_off(**_):
    return False


# --- safety check and turn analysis together ------------------------------------------

def test_safety_check_and_turn_analysis_run_at_the_same_time(monkeypatch):
    async def run():
        main, engine, sessions, client, _current = await _setup(monkeypatch)
        patch_onboarded_user(main, monkeypatch)
        safety_started = asyncio.Event()
        analysis_started = asyncio.Event()
        analysis = TurnAnalysis(intent=UserIntent.OTHER, concise_reason="test")
        used = []

        async def assess(**_):
            safety_started.set()
            # Times out if the analysis only starts after the safety check.
            await asyncio.wait_for(analysis_started.wait(), timeout=2)
            return SimpleNamespace(
                level=SafetyLevel.NONE,
                category=None,
                bypass_normal_chat=False,
                permitted_gmmar_context=None,
                response_message=None,
            )

        async def analyze(**_):
            analysis_started.set()
            await asyncio.wait_for(safety_started.wait(), timeout=2)
            return analysis

        async def respond(**kwargs):
            used.append(await kwargs["early_analysis"])
            return ChatResponse(message="That sounds lovely.")

        monkeypatch.setattr(main, "safety_service", SimpleNamespace(assess=assess))
        monkeypatch.setattr(main.chatbot_service.gmmar_orchestrator.analyzer, "analyze", analyze)
        monkeypatch.setattr(main.chatbot_service, "respond", respond)
        monkeypatch.setattr(main.memory_repository, "is_enabled", _memory_off)
        try:
            conversation = (await client.post("/conversations", json={})).json()["id"]
            reply = await send(main, sessions, conversation, "I went to the garden.")
            assert reply.message == "That sounds lovely."
            assert used == [analysis]
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_a_message_the_safety_check_stops_never_uses_the_analysis(monkeypatch):
    async def run():
        main, engine, sessions, client, _current = await _setup(monkeypatch)
        patch_onboarded_user(main, monkeypatch)
        analysis_cancelled = asyncio.Event()

        class FailingClassifier:
            async def classify(self, **_):
                raise RuntimeError("model unavailable in tests")

        async def analyze(**_):
            try:
                await asyncio.Event().wait()  # never finishes on its own
            except asyncio.CancelledError:
                analysis_cancelled.set()
                raise

        async def respond(**_):
            raise AssertionError("an emergency must not reach the normal reply")

        monkeypatch.setattr(
            main,
            "safety_service",
            SafetyService(classifier=FailingClassifier(), resources=SAFETY_RESOURCES_BY_REGION["default"]),
        )
        monkeypatch.setattr(main.chatbot_service.gmmar_orchestrator.analyzer, "analyze", analyze)
        monkeypatch.setattr(main.chatbot_service, "respond", respond)
        try:
            conversation = (await client.post("/conversations", json={})).json()["id"]
            reply = await send(main, sessions, conversation, "I can't breathe")
            assert reply.needs_escalation
            await asyncio.wait_for(analysis_cancelled.wait(), timeout=2)
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())
