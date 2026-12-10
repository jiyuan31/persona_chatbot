"""The "How often should I ask how you're doing?" setting.

It paces the daily mood question (the greeting here; the browser keeps the
day it was last asked) and the caregiver check-in, and is saved with the
other mood settings.
"""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.conversation.greeting import greeting_asks_mood, render_greeting
from backend.conversation.repository import ConversationPrivacyMode
from backend.database.base import Base
from backend.gmmar.caregiving import (
    CHECK_IN_COOLDOWN,
    FEW_TIMES_A_WEEK_CHECK_IN_COOLDOWN,
    check_in_cooldown,
)
from backend.gmmar.initiative import FollowUpFrequency
from backend.gmmar.models import Affect, GMMARStage, Subject, TurnAnalysis, UserIntent
from backend.gmmar.session_modes import SessionType
from backend.memory.models import CheckInFrequency, MemorySettingsRequest
from backend.memory.repository import check_in_frequency_of
from backend.safety.models import SafetyAssessment, SafetyCategory, SafetyLevel
from backend.schemas import ChatRequest, ChatResponse
from backend.user_profile.definition import get_profile_defaults

CAREGIVER = {
    **get_profile_defaults(),
    "caregiver_role": "caregiver",
    "care_recipient_relationship": "parent",
}


def test_each_frequency_sets_the_wait_between_caregiver_check_ins():
    assert check_in_cooldown("daily") == CHECK_IN_COOLDOWN
    assert check_in_cooldown(CheckInFrequency.DAILY) == CHECK_IN_COOLDOWN
    assert check_in_cooldown(CheckInFrequency.FEW_TIMES_A_WEEK) == FEW_TIMES_A_WEEK_CHECK_IN_COOLDOWN
    # Three days, less the same slack as the daily wait.
    assert FEW_TIMES_A_WEEK_CHECK_IN_COOLDOWN == timedelta(hours=68)
    assert check_in_cooldown(CheckInFrequency.ON_REQUEST) is None


def test_the_greeting_never_asks_with_only_when_i_bring_it_up():
    common = {
        "session_type": SessionType.TALK,
        "follow_up_frequency": FollowUpFrequency.SOMETIMES,
        "ask_mood": True,
    }
    assert greeting_asks_mood(**common) is True
    assert greeting_asks_mood(**common, check_in_frequency="daily") is True
    assert greeting_asks_mood(**common, check_in_frequency="few_times_a_week") is True
    assert greeting_asks_mood(**common, check_in_frequency="on_request") is False
    # Not the mood greeting, nor the ordinary greeting that asks the same thing.
    for variant in range(6):
        text = render_greeting(
            **common,
            assistant_name="Mei",
            preferred_name=None,
            local_hour=9,
            variant=variant,
            check_in_frequency=CheckInFrequency.ON_REQUEST,
        )
        assert "How are you doing" not in text
    # Ordinary greetings no longer ask it at all, whatever the setting
    # (test_greeting.py, test_only_the_mood_greeting_asks_how_you_are), so
    # three different ordinary wordings are still offered here.
    ordinary = {
        render_greeting(
            session_type=SessionType.TALK,
            follow_up_frequency=FollowUpFrequency.SOMETIMES,
            assistant_name="Mei",
            preferred_name=None,
            variant=variant,
            check_in_frequency=CheckInFrequency.ON_REQUEST,
        )
        for variant in range(3)
    }
    assert len(ordinary) == 3
    assert not any("How are you doing" in text for text in ordinary)


def test_an_unknown_stored_value_reads_as_daily():
    class Stored:
        check_in_frequency = "hourly"

    assert check_in_frequency_of(None) == CheckInFrequency.DAILY
    assert check_in_frequency_of(Stored()) == CheckInFrequency.DAILY
    with pytest.raises(ValidationError):
        MemorySettingsRequest(check_in_frequency="hourly")


def _engine():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    return engine, async_sessionmaker(engine, expire_on_commit=False)


def test_the_setting_is_saved_and_leaves_the_others_alone(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    import backend.main as main

    async def run():
        engine, sessions = _engine()
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        async with sessions() as session:
            before = await main.get_memory_settings(user_id="frequency-user", session=session)
        async with sessions() as session:
            await main.update_memory_settings(
                MemorySettingsRequest(mood_tracking_enabled=False),
                user_id="frequency-user",
                session=session,
            )
        async with sessions() as session:
            changed = await main.update_memory_settings(
                MemorySettingsRequest(check_in_frequency=CheckInFrequency.FEW_TIMES_A_WEEK),
                user_id="frequency-user",
                session=session,
            )
        async with sessions() as session:
            after = await main.get_memory_settings(user_id="frequency-user", session=session)
        await engine.dispose()
        return before, changed, after

    before, changed, after = asyncio.run(run())
    assert before.check_in_frequency == CheckInFrequency.DAILY
    assert changed.check_in_frequency == CheckInFrequency.FEW_TIMES_A_WEEK
    assert after.check_in_frequency == CheckInFrequency.FEW_TIMES_A_WEEK
    assert after.mood_tracking_enabled is False
    assert after.memory_enabled is True


def check_in_allowed_for(monkeypatch, frequency: CheckInFrequency, *, last_check_in_ago: timedelta | None):
    """One caregiver turn; return the check_in_allowed the reply was planned with."""
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    import backend.main as main

    async def run():
        engine, sessions = _engine()
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        seen = []

        class FakeSafetyService:
            async def assess(self, **_):
                return SafetyAssessment(level=SafetyLevel.NONE, category=SafetyCategory.NONE, source="test")

        async def analyze_turn(**_):
            return TurnAnalysis(
                intent=UserIntent.EMOTIONAL_DISCLOSURE,
                subject=Subject.CARE_RECIPIENT,
                affect=Affect.NEUTRAL,
                concise_reason="test",
            )

        async def respond(**kwargs):
            seen.append(kwargs.get("check_in_allowed"))
            result = await kwargs["early_analysis"]
            return ChatResponse(
                message="That sounds like a lot.",
                gmmar_stage=GMMARStage.MIRROR,
                subject=result.subject.value,
                affect=result.affect.value,
            )

        last = None if last_check_in_ago is None else datetime.now(UTC) - last_check_in_ago

        async def last_check_in_at(*, session, user_id, since):
            return last if last is not None and last >= since else None

        async def nothing(*_args, **_kwargs):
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
        monkeypatch.setattr(main.conversation_repository, "last_check_in_at", last_check_in_at)
        monkeypatch.setattr(main.chatbot_service, "analyze_turn", analyze_turn)
        monkeypatch.setattr(main.chatbot_service, "respond", respond)
        monkeypatch.setattr(main.knowledge_service, "search", nothing)
        monkeypatch.setattr(main, "safety_service", FakeSafetyService())

        async with sessions() as session:
            async with session.begin():
                await main.conversation_repository.create(
                    session=session,
                    user_id="frequency-user",
                    conversation_id="frequency-conversation",
                    privacy_mode=ConversationPrivacyMode.SAVED,
                    session_type=SessionType.TALK,
                )
            await main.update_memory_settings(
                MemorySettingsRequest(check_in_frequency=frequency),
                user_id="frequency-user",
                session=session,
            )
            await main.chat(
                ChatRequest(conversation_id="frequency-conversation", message="Mom forgot my name today."),
                user_id="frequency-user",
                session=session,
            )
        await engine.dispose()
        return seen

    return asyncio.run(run())


def test_daily_check_ins_wait_about_a_day(monkeypatch):
    assert check_in_allowed_for(monkeypatch, CheckInFrequency.DAILY, last_check_in_ago=None) == [True]
    assert check_in_allowed_for(monkeypatch, CheckInFrequency.DAILY, last_check_in_ago=timedelta(hours=2)) == [False]
    assert check_in_allowed_for(monkeypatch, CheckInFrequency.DAILY, last_check_in_ago=timedelta(days=2)) == [True]


def test_a_few_times_a_week_waits_about_three_days(monkeypatch):
    allowed = check_in_allowed_for(
        monkeypatch, CheckInFrequency.FEW_TIMES_A_WEEK, last_check_in_ago=timedelta(days=2)
    )
    assert allowed == [False]
    allowed = check_in_allowed_for(
        monkeypatch, CheckInFrequency.FEW_TIMES_A_WEEK, last_check_in_ago=timedelta(days=3)
    )
    assert allowed == [True]


def test_only_when_i_bring_it_up_never_checks_in_on_its_own(monkeypatch):
    assert check_in_allowed_for(monkeypatch, CheckInFrequency.ON_REQUEST, last_check_in_ago=None) == [False]
