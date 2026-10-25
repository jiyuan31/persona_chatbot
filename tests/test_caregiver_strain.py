"""Caregiver mode, phase 6: mood over time and support for worn-out caregivers."""

import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.database.base import Base
from backend.gmmar.caregiving import (
    NUDGE_COOLDOWN,
    STRAIN_RUN,
    STRAIN_WINDOW_COUNT,
    CheckIn,
    MoodRecord,
    SupportNudge,
    caregiving_instruction,
    check_in_done,
    decide_support_nudge,
    is_strained_care_turn,
    plan_caregiving,
)
from backend.gmmar.initiative import QuestionPolicy
from backend.gmmar.models import (
    Affect,
    ConversationState,
    GMMARStage,
    HealthTopic,
    Subject,
    TurnAnalysis,
    UserIntent,
)
from backend.gmmar.session_modes import SessionType
from backend.safety.models import SafetyAssessment, SafetyCategory, SafetyLevel
from backend.schemas import ChatRequest, ChatResponse
from backend.user_profile.definition import get_profile_defaults

NOW = datetime(2026, 10, 25, 12, tzinfo=UTC)


def analysis(subject=Subject.CARE_RECIPIENT, affect=Affect.TIRED, **fields):
    return TurnAnalysis(
        intent=UserIntent.EMOTIONAL_DISCLOSURE,
        subject=subject,
        affect=affect,
        concise_reason="test",
        **fields,
    )


def records(*strained, hours_apart=1, nudged_at=None):
    """Earlier turns, newest first."""
    return [
        MoodRecord(
            strained=value,
            nudged=index == nudged_at,
            created_at=NOW - timedelta(hours=hours_apart * (index + 1)),
        )
        for index, value in enumerate(strained)
    ]


def nudge(recent, *, strained_now=True, message="I'm so tired of this.", session_type=SessionType.TALK):
    return decide_support_nudge(
        strained_now=strained_now,
        recent=recent,
        now=NOW,
        user_message=message,
        session_type=session_type,
    )


# --- what counts as strain -----------------------------------------------------------

def test_strain_is_a_caregiver_sounding_worn_out_about_caregiving():
    assert is_strained_care_turn(analysis(), caregiver=True)
    assert is_strained_care_turn(analysis(Subject.BOTH, Affect.FRUSTRATED), caregiver=True)
    assert is_strained_care_turn(
        analysis(Subject.SELF, health_topics=[HealthTopic.CAREGIVING]),
        caregiver=True,
    )


def test_not_strain():
    assert not is_strained_care_turn(analysis(), caregiver=False)
    assert not is_strained_care_turn(analysis(affect=Affect.NEUTRAL), caregiver=True)
    assert not is_strained_care_turn(analysis(affect=Affect.UNCERTAIN), caregiver=True)
    # Sad about something else entirely.
    assert not is_strained_care_turn(analysis(Subject.SELF, Affect.SAD), caregiver=True)
    assert not is_strained_care_turn(analysis(Subject.UNCLEAR), caregiver=True)


# --- when to suggest support ------------------------------------------------------------

def test_nudge_after_a_run_of_strained_turns():
    assert nudge(records(*[True] * (STRAIN_RUN - 1))) == SupportNudge.RUN
    assert nudge(records(*[True] * (STRAIN_RUN - 2))) is None
    assert nudge(records(True, False, True)) is None


def test_nudge_after_many_strained_turns_in_a_week():
    spread = records(True, False, True, False, True, False, True, False, True, hours_apart=12)
    assert sum(r.strained for r in spread) + 1 >= STRAIN_WINDOW_COUNT
    assert nudge(spread) == SupportNudge.WEEK


def test_old_strain_does_not_count():
    old = records(*[True] * 10, hours_apart=24 * 8)
    old[0] = MoodRecord(strained=False, nudged=False, created_at=NOW - timedelta(hours=1))
    assert nudge(old) is None


def test_no_nudge_during_cooldown_or_when_not_strained_now():
    recent = records(True, True, True, nudged_at=2)
    assert NOW - recent[2].created_at < NUDGE_COOLDOWN
    assert nudge(recent) is None
    assert nudge(records(True, True), strained_now=False) is None


def test_no_nudge_while_venting_or_journaling():
    recent = records(True, True)
    assert nudge(recent, message="I just need to vent") is None
    assert nudge(recent, message="not now") is None
    assert nudge(recent, session_type=SessionType.JOURNAL) is None


# --- what the reply is told -------------------------------------------------------------

def test_nudge_replaces_the_check_in_and_counts_as_one():
    plan = plan_caregiving(
        analysis=analysis(),
        state=ConversationState(care_turns_since_check_in=5),
        question_policy=QuestionPolicy(True, "allowed"),
        session_type=SessionType.TALK,
        support_nudge=True,
    )
    assert plan.support_nudge and plan.check_in == CheckIn.NONE
    instruction = caregiving_instruction(plan, analysis=analysis())
    assert "CAREGIVER SUPPORT" in instruction
    assert "CAREGIVER CHECK-IN" not in instruction
    assert "do not say that you noticed or tracked" in instruction
    assert check_in_done(plan, "No question here.")


def test_nudge_on_a_turn_about_the_user():
    own = analysis(Subject.SELF, health_topics=[HealthTopic.CAREGIVING])
    plan = plan_caregiving(
        analysis=own,
        state=ConversationState(),
        question_policy=QuestionPolicy(True, "allowed"),
        session_type=SessionType.TALK,
        support_nudge=True,
    )
    assert "CAREGIVER SUPPORT" in caregiving_instruction(plan, analysis=own)
    assert "CAREGIVING\n" not in caregiving_instruction(plan, analysis=own)


# --- /chat end to end ----------------------------------------------------------------------

CAREGIVER = {
    **get_profile_defaults(),
    "caregiver_role": "caregiver",
    "care_recipient_relationship": "parent",
}


def test_chat_records_mood_and_nudges_once(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    import backend.main as main

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        seen = {"nudges": [], "plans": []}

        class FakeSafetyService:
            async def assess(self, **_):
                return SafetyAssessment(
                    level=SafetyLevel.NONE,
                    category=SafetyCategory.NONE,
                    source="test",
                )

        async def analyze_turn(**_):
            return analysis()

        async def respond(**kwargs):
            seen["nudges"].append(kwargs.get("support_nudge"))
            result = await kwargs["early_analysis"]
            return ChatResponse(
                message="That sounds exhausting.",
                gmmar_stage=GMMARStage.MIRROR,
                subject=result.subject.value,
                affect=result.affect.value,
            )

        async def search(*, session, plan, **_):
            seen["plans"].append(plan)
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
                    user_id="caregiver-user",
                    conversation_id="strain-conversation",
                )
            for _ in range(STRAIN_RUN + 1):
                responses.append(
                    await main.chat(
                        ChatRequest(
                            conversation_id="strain-conversation",
                            message="Mom was up all night again and I'm worn out.",
                        ),
                        user_id="caregiver-user",
                        session=session,
                    )
                )
        await engine.dispose()
        return responses, seen

    responses, seen = asyncio.run(run())
    metadata = [response.assistant_message.metadata for response in responses]

    # Mood is recorded on every reply.
    assert all(item["affect"] == "tired" for item in metadata)
    assert all(item["caregiver_strain"] is True for item in metadata)
    # The third strained turn in a row suggests support; the next is in the cooldown.
    assert seen["nudges"] == [False, False, True, False]
    assert [item.get("support_nudge") for item in metadata] == [None, None, "run", None]
    # The nudge turn also searches the approved caregiving sources.
    assert "caregiving" in seen["plans"][STRAIN_RUN - 1].topics
    assert "caregiving" not in seen["plans"][0].topics
