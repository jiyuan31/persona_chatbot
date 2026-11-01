import asyncio
from uuid import UUID

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.database.base import Base
from backend.memory.models import (
    MemoryCandidate,
    MemoryDecisionRequest,
    MemoryExtractionResult,
    MemorySensitivity,
    MemoryType,
)
from backend.schemas import ChatRequest, ChatResponse


def test_chat_persists_history_and_uses_confirmed_memory(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    import backend.main as main

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        calls = []

        async def get_persona(_user_id, session=None):
            return {"values": {}, "onboarding_completed": True}

        async def get_avatar(_user_id, session=None):
            return {"source": "none"}

        async def get_profile(_user_id):
            return None

        async def respond(**kwargs):
            calls.append(kwargs)
            return ChatResponse(message="A concise reply.")

        async def extract(**kwargs):
            if kwargs["user_message"] != "I prefer short answers.":
                return MemoryExtractionResult()
            return MemoryExtractionResult(
                candidates=[
                    MemoryCandidate(
                        memory_type=MemoryType.STABLE_PREFERENCE,
                        key="preferred_response_length",
                        value="Prefers short answers",
                        confidence=0.95,
                        sensitivity=MemorySensitivity.LOW,
                        explicitly_stated=True,
                        suitable_for_long_term_memory=True,
                    )
                ]
            )

        monkeypatch.setattr(
            main.persona_repository,
            "get_by_user",
            get_persona,
        )
        monkeypatch.setattr(
            main.avatar_repository,
            "get_by_user",
            get_avatar,
        )
        monkeypatch.setattr(
            main.user_profile_repository,
            "get_by_user",
            get_profile,
        )
        monkeypatch.setattr(main, "safety_service", None)
        monkeypatch.setattr(main.chatbot_service, "respond", respond)
        monkeypatch.setattr(main.memory_extractor, "extract", extract)

        async with sessions() as session:
            # /chat no longer creates conversations implicitly.
            async with session.begin():
                await main.conversation_repository.create(
                    session=session,
                    user_id="user",
                    conversation_id="conversation",
                )
            first_response = await main.chat(
                ChatRequest(
                    conversation_id="conversation",
                    message="I prefer short answers.",
                    recent_history=[
                        {"role": "model", "text": "Untrusted client history"}
                    ],
                ),
                user_id="user",
                session=session,
            )
            assert len(first_response.memory_candidates) == 1
            memory_id = UUID(first_response.memory_candidates[0].id)

            await main.decide_memory(
                memory_id=memory_id,
                request=MemoryDecisionRequest(decision="confirm"),
                user_id="user",
                session=session,
            )
            await main.chat(
                ChatRequest(
                    conversation_id="conversation",
                    message="What should I read?",
                ),
                user_id="user",
                session=session,
            )

            assert calls[0]["recent_history"] == []
            assert [
                (item.role, item.text)
                for item in calls[1]["recent_history"]
            ] == [
                ("user", "I prefer short answers."),
                ("model", "A concise reply."),
            ]
            memory_context = calls[1]["approved_context"][0]["content"]
            assert "Prefers short answers" in memory_context
            assert str(memory_id) not in memory_context

        await engine.dispose()

    asyncio.run(run())


def walking(key):
    return MemoryCandidate(
        memory_type=MemoryType.ROUTINE,
        key=key,
        value="Wants to walk every day",
        confidence=0.95,
        sensitivity=MemorySensitivity.LOW,
        explicitly_stated=True,
        suitable_for_long_term_memory=True,
    )


def test_memory_offers_stay_in_their_conversation_and_are_not_repeated(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    import backend.main as main

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        extracted = []

        async def get_persona(_user_id, session=None):
            return {"values": {}, "onboarding_completed": True}

        async def get_avatar(_user_id, session=None):
            return {"source": "none"}

        async def get_profile(_user_id):
            return None

        async def respond(**kwargs):
            return ChatResponse(message="A reply.")

        async def extract(**kwargs):
            extracted.append(kwargs["user_message"])
            # The same fact, under a new key each time it is re-read.
            return MemoryExtractionResult(candidates=[walking(f"walking_goal_{len(extracted)}")])

        monkeypatch.setattr(main.persona_repository, "get_by_user", get_persona)
        monkeypatch.setattr(main.avatar_repository, "get_by_user", get_avatar)
        monkeypatch.setattr(main.user_profile_repository, "get_by_user", get_profile)
        monkeypatch.setattr(main, "safety_service", None)
        monkeypatch.setattr(main.chatbot_service, "respond", respond)
        monkeypatch.setattr(main.memory_extractor, "extract", extract)

        async def chat(conversation_id, message, interaction=None):
            async with sessions() as session:
                return await main.chat(
                    ChatRequest(conversation_id=conversation_id, message=message, interaction=interaction),
                    user_id="user",
                    session=session,
                )

        async with sessions() as session:
            async with session.begin():
                for conversation_id in ("walks", "sleep"):
                    await main.conversation_repository.create(
                        session=session, user_id="user", conversation_id=conversation_id
                    )

        offered = await chat("walks", "I'd like to walk every day.")
        assert [c.value for c in offered.memory_candidates] == ["Wants to walk every day"]

        # A reply button says nothing new, so nothing is extracted from it.
        await chat("walks", "Keep talking", interaction="keep_talking")
        assert extracted == ["I'd like to walk every day."]

        # The unanswered walking offer is not shown in another conversation,
        # and the same value under another key is not offered again.
        elsewhere = await chat("sleep", "I went to bed early last night.")
        assert elsewhere.memory_candidates == []
        assert len(extracted) == 2
        async with sessions() as session:
            assert len(await main.memory_repository.get_pending(session=session, user_id="user", limit=5)) == 1

        await engine.dispose()

    asyncio.run(run())


def test_memory_extraction_is_skipped_when_the_analysis_finds_nothing_lasting(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    import backend.main as main
    from backend.gmmar.models import TurnAnalysis, UserIntent
    from backend.safety import SafetyAssessment, SafetyCategory, SafetyLevel

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        extracted = []
        lasting = {"I'd like to walk every day.": True, "I'm sitting in the garden.": False}

        async def get_persona(_user_id, session=None):
            return {"values": {}, "onboarding_completed": True}

        async def get_avatar(_user_id, session=None):
            return {"source": "none"}

        async def get_profile(_user_id):
            return None

        class CalmSafety:
            async def assess(self, **kwargs):
                return SafetyAssessment(level=SafetyLevel.NONE, category=SafetyCategory.NONE, source="test")

        async def analyze_turn(**kwargs):
            return TurnAnalysis(
                intent=UserIntent.OTHER,
                states_lasting_fact=lasting[kwargs["user_message"]],
                concise_reason="test",
            )

        async def respond(**kwargs):
            await kwargs["early_analysis"]  # As the real respond() does.
            return ChatResponse(message="A reply.")

        async def extract(**kwargs):
            extracted.append(kwargs["user_message"])
            return MemoryExtractionResult(candidates=[walking("walking_goal")])

        monkeypatch.setattr(main.persona_repository, "get_by_user", get_persona)
        monkeypatch.setattr(main.avatar_repository, "get_by_user", get_avatar)
        monkeypatch.setattr(main.user_profile_repository, "get_by_user", get_profile)
        monkeypatch.setattr(main, "safety_service", CalmSafety())
        monkeypatch.setattr(main.chatbot_service, "analyze_turn", analyze_turn)
        monkeypatch.setattr(main.chatbot_service, "respond", respond)
        monkeypatch.setattr(main.memory_extractor, "extract", extract)

        async with sessions() as session:
            async with session.begin():
                await main.conversation_repository.create(session=session, user_id="user", conversation_id="c")

        for message in lasting:
            async with sessions() as session:
                await main.chat(ChatRequest(conversation_id="c", message=message), user_id="user", session=session)
        await main.wait_for_background_work()
        # Only the message with something lasting in it cost an extraction call.
        assert extracted == ["I'd like to walk every day."]

        await engine.dispose()

    asyncio.run(run())
