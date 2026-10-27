"""The "Track my mood" setting: when mood is recorded, and the settings API."""

import asyncio

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.conversation.repository import ConversationPrivacyMode
from backend.database.base import Base
from backend.gmmar.caregiving import STRAIN_RUN
from backend.gmmar.models import Affect, GMMARStage, Subject, TurnAnalysis, UserIntent
from backend.gmmar.session_modes import SessionType
from backend.memory.models import MemorySettingsRequest
from backend.safety.models import SafetyAssessment, SafetyCategory, SafetyLevel
from backend.schemas import ChatRequest, ChatResponse
from backend.user_profile.definition import get_profile_defaults

CAREGIVER = {
    **get_profile_defaults(),
    "caregiver_role": "caregiver",
    "care_recipient_relationship": "parent",
}


def run_chat(
    monkeypatch,
    *,
    mood_tracking: bool,
    privacy_mode=ConversationPrivacyMode.SAVED,
    session_type=SessionType.TALK,
    turns=STRAIN_RUN + 1,
):
    """Send strained caregiver turns; return the reply metadata and the nudges asked for."""
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    import backend.main as main

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        nudges = []

        class FakeSafetyService:
            async def assess(self, **_):
                return SafetyAssessment(
                    level=SafetyLevel.NONE,
                    category=SafetyCategory.NONE,
                    source="test",
                )

        async def analyze_turn(**_):
            return TurnAnalysis(
                intent=UserIntent.EMOTIONAL_DISCLOSURE,
                subject=Subject.CARE_RECIPIENT,
                affect=Affect.TIRED,
                concise_reason="test",
            )

        async def respond(**kwargs):
            nudges.append(kwargs.get("support_nudge"))
            result = await kwargs["early_analysis"]
            return ChatResponse(
                message="That sounds exhausting.",
                gmmar_stage=GMMARStage.MIRROR,
                subject=result.subject.value,
                affect=result.affect.value,
            )

        async def search(**_):
            return []

        async def get_persona(_user_id, session=None):
            return {"values": {}, "onboarding_completed": True}

        async def get_avatar(_user_id, session=None):
            return {"source": "none"}

        async def get_profile(_user_id):
            return {"values": CAREGIVER}

        async def no_summary(**_kwargs):
            return None

        async def memory_disabled(**_kwargs):
            return False

        monkeypatch.setattr(main.persona_repository, "get_by_user", get_persona)
        monkeypatch.setattr(main.avatar_repository, "get_by_user", get_avatar)
        monkeypatch.setattr(main.user_profile_repository, "get_by_user", get_profile)
        monkeypatch.setattr(main.conversation_summary_repository, "get", no_summary)
        monkeypatch.setattr(main.memory_repository, "is_enabled", memory_disabled)
        monkeypatch.setattr(main.chatbot_service, "analyze_turn", analyze_turn)
        monkeypatch.setattr(main.chatbot_service, "respond", respond)
        monkeypatch.setattr(main.knowledge_service, "search", search)
        monkeypatch.setattr(main, "safety_service", FakeSafetyService())

        responses = []
        async with sessions() as session:
            async with session.begin():
                await main.conversation_repository.create(
                    session=session,
                    user_id="mood-user",
                    conversation_id="mood-conversation",
                    privacy_mode=privacy_mode,
                    session_type=session_type,
                )
            if not mood_tracking:
                await main.update_memory_settings(
                    MemorySettingsRequest(mood_tracking_enabled=False),
                    user_id="mood-user",
                    session=session,
                )
            for _ in range(turns):
                responses.append(
                    await main.chat(
                        ChatRequest(
                            conversation_id="mood-conversation",
                            message="Mom was up all night again and I'm worn out.",
                        ),
                        user_id="mood-user",
                        session=session,
                    )
                )
        await engine.dispose()
        return [r.assistant_message.metadata for r in responses], nudges

    return asyncio.run(run())


def test_mood_is_recorded_by_default_in_journaling(monkeypatch):
    metadata, _ = run_chat(
        monkeypatch,
        mood_tracking=True,
        session_type=SessionType.JOURNAL,
        turns=1,
    )
    assert metadata[0]["affect"] == "tired"


def test_turning_mood_tracking_off_records_no_mood_and_no_nudge(monkeypatch):
    metadata, nudges = run_chat(monkeypatch, mood_tracking=False)
    for item in metadata:
        assert "affect" not in item
        assert "caregiver_strain" not in item
        assert "support_nudge" not in item
    assert not any(nudges)


def test_private_sessions_never_record_mood(monkeypatch):
    metadata, nudges = run_chat(
        monkeypatch,
        mood_tracking=True,
        privacy_mode=ConversationPrivacyMode.EPHEMERAL,
    )
    assert all("affect" not in item for item in metadata)
    assert not any(nudges)


def test_settings_update_leaves_omitted_settings_unchanged(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    import backend.main as main

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        async with sessions() as session:
            initial = await main.get_memory_settings(user_id="settings-user", session=session)
            mood_off = await main.update_memory_settings(
                MemorySettingsRequest(mood_tracking_enabled=False),
                user_id="settings-user",
                session=session,
            )
            memory_off = await main.update_memory_settings(
                MemorySettingsRequest(memory_enabled=False),
                user_id="settings-user",
                session=session,
            )
        await engine.dispose()
        return initial, mood_off, memory_off

    initial, mood_off, memory_off = asyncio.run(run())
    assert initial.memory_enabled and initial.mood_tracking_enabled
    assert mood_off.memory_enabled and not mood_off.mood_tracking_enabled
    assert not memory_off.memory_enabled and not memory_off.mood_tracking_enabled
