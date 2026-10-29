"""Mood over time for every user, not only caregivers: a run of low turns
across saved conversations gets the same gentle offer of support, with
general wording (someone they trust, something they enjoy)."""

import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.database.base import Base
from backend.database.models import Message
from backend.gmmar.caregiving import (
    STRAIN_RUN,
    SupportForm,
    SupportKind,
    caregiving_instruction,
    is_low_mood_turn,
    plan_caregiving,
    update_support_offer,
)
from backend.gmmar.initiative import QuestionPolicy
from backend.gmmar.models import (
    Affect,
    ConversationState,
    GMMARStage,
    Subject,
    TurnAnalysis,
    UserIntent,
)
from backend.gmmar.session_modes import SessionType
from backend.safety.models import SafetyAssessment, SafetyCategory, SafetyLevel
from backend.schemas import ChatRequest, ChatResponse

ALLOWED = QuestionPolicy(allowed=True, reason="allowed")


def analysis(subject=Subject.SELF, affect=Affect.SAD, **fields):
    return TurnAnalysis(
        intent=fields.pop("intent", UserIntent.EMOTIONAL_DISCLOSURE),
        affect=affect,
        subject=subject,
        concise_reason="test",
        **fields,
    )


def test_low_mood_is_about_the_user_themself():
    assert is_low_mood_turn(analysis())
    assert is_low_mood_turn(analysis(affect=Affect.TIRED, subject=Subject.BOTH))
    assert not is_low_mood_turn(analysis(affect=Affect.NEUTRAL))
    assert not is_low_mood_turn(analysis(affect=Affect.POSITIVE))
    # "Mom is anxious" is not the user's own mood.
    assert not is_low_mood_turn(analysis(subject=Subject.CARE_RECIPIENT))


def test_wellbeing_support_has_its_own_wording_and_carries_to_a_yes():
    low = analysis()
    plan = plan_caregiving(
        analysis=low,
        state=ConversationState(),
        question_policy=ALLOWED,
        session_type=SessionType.TALK,
        stage=GMMARStage.MIRROR,
        support_nudge=True,
        support_kind=SupportKind.WELLBEING,
    )
    assert plan.support == SupportForm.OFFER
    instruction = caregiving_instruction(plan, analysis=low)
    assert "sounded low" in instruction
    assert "caring for someone" not in instruction.lower()
    assert "diagnose" in instruction

    state = update_support_offer(ConversationState(), plan=plan, message="Would it help to talk about it?")
    assert state.support_offer_pending and state.support_offer_wellbeing

    yes = analysis(intent=UserIntent.ACCEPTANCE, affect=Affect.NEUTRAL)
    accepted = plan_caregiving(
        analysis=yes,
        state=state,
        question_policy=ALLOWED,
        session_type=SessionType.TALK,
        stage=GMMARStage.RECOMMEND,
    )
    assert accepted.support_accepted and accepted.support_kind == SupportKind.WELLBEING
    assert "said yes to talking about what might help" in caregiving_instruction(accepted, analysis=yes)


def run_chat(
    monkeypatch,
    *,
    turns,
    turn_analysis,
    profile=None,
    mood_tracking=True,
    session_type=SessionType.TALK,
    cautions=(),
):
    """Send ``turns`` messages as a user (not a caregiver by default); the
    turns numbered in ``cautions`` (from 0) are rated caution by safety."""
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    import backend.main as main

    calls = []
    assessed = []

    class FakeSafetyService:
        async def assess(self, **_):
            turn = len(assessed)
            assessed.append(turn)
            if turn in cautions:
                return SafetyAssessment(
                    level=SafetyLevel.CAUTION,
                    category=SafetyCategory.OTHER,
                    source="test",
                    response_message="This is worth discussing with a professional.",
                    permitted_gmmar_context="A safety caution is active.",
                )
            return SafetyAssessment(level=SafetyLevel.NONE, category=SafetyCategory.NONE, source="test")

    async def analyze_turn(**_):
        return turn_analysis

    async def respond(**kwargs):
        calls.append(kwargs)
        result = await kwargs["early_analysis"]
        return ChatResponse(
            message="That sounds hard.",
            gmmar_stage=GMMARStage.MIRROR,
            subject=result.subject.value,
            affect=result.affect.value,
            support_form="offer" if kwargs.get("support_nudge") else None,
        )

    async def get_persona(_user_id, session=None):
        return {"values": {}, "onboarding_completed": True}

    async def get_avatar(_user_id, session=None):
        return {"source": "none"}

    async def get_profile(_user_id):
        return {"values": profile} if profile else None

    async def no_summary(**_kwargs):
        return None

    async def memory_disabled(**_kwargs):
        return False

    async def tracking(**_kwargs):
        return mood_tracking

    async def no_sources(**_kwargs):
        return []

    monkeypatch.setattr(main.persona_repository, "get_by_user", get_persona)
    monkeypatch.setattr(main.avatar_repository, "get_by_user", get_avatar)
    monkeypatch.setattr(main.user_profile_repository, "get_by_user", get_profile)
    monkeypatch.setattr(main.conversation_summary_repository, "get", no_summary)
    monkeypatch.setattr(main.memory_repository, "is_enabled", memory_disabled)
    monkeypatch.setattr(main.memory_repository, "is_mood_tracking_enabled", tracking)
    monkeypatch.setattr(main.chatbot_service, "analyze_turn", analyze_turn)
    monkeypatch.setattr(main.chatbot_service, "respond", respond)
    monkeypatch.setattr(main.knowledge_service, "search", no_sources)
    monkeypatch.setattr(main, "safety_service", FakeSafetyService())

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with sessions() as session:
                # Spread over two conversations: the pattern is across them.
                async with session.begin():
                    for conversation_id in ("first", "second"):
                        await main.conversation_repository.create(
                            session=session,
                            user_id="user",
                            conversation_id=conversation_id,
                            session_type=session_type,
                        )
                for turn in range(turns):
                    await main.chat(
                        ChatRequest(
                            conversation_id="first" if turn < 2 else "second",
                            message="I've been feeling really down lately.",
                        ),
                        user_id="user",
                        session=session,
                    )
                rows = await session.execute(
                    select(Message.message_metadata)
                    .where(Message.role == "assistant")
                    .order_by(Message.created_at)
                )
                return [row[0] or {} for row in rows]
        finally:
            await engine.dispose()

    return calls, asyncio.run(run())


def test_any_user_who_sounds_low_for_a_while_is_offered_support(monkeypatch):
    calls, metadata = run_chat(monkeypatch, turns=STRAIN_RUN + 1, turn_analysis=analysis())
    assert all(item.get("low_mood") for item in metadata)
    nudges = [call.get("support_nudge") for call in calls]
    # The run spans two conversations; then the cooldown holds it back.
    assert nudges == [False] * (STRAIN_RUN - 1) + [True, False]
    assert calls[STRAIN_RUN - 1]["support_kind"] == SupportKind.WELLBEING
    nudged = metadata[STRAIN_RUN - 1]
    assert nudged["support_nudge"] == "run" and nudged["support_kind"] == "wellbeing"
    # Never caregiver strain for someone who is not a caregiver.
    assert not any(item.get("caregiver_strain") for item in metadata)


def test_caution_turns_count_but_support_waits_for_an_unflagged_turn(monkeypatch):
    # Seen live: "I've been feeling really down this week" was rated caution.
    calls, metadata = run_chat(
        monkeypatch, turns=STRAIN_RUN + 1, turn_analysis=analysis(), cautions=(0, 2)
    )
    assert all(item.get("low_mood") for item in metadata)
    nudges = [call.get("support_nudge") for call in calls]
    # Turn 3 has a run behind it but is flagged; turn 4 is not.
    assert nudges == [False, False, False, True]


def test_neutral_turns_are_not_low_mood(monkeypatch):
    calls, metadata = run_chat(monkeypatch, turns=STRAIN_RUN + 1, turn_analysis=analysis(affect=Affect.NEUTRAL))
    assert not any(item.get("low_mood") for item in metadata)
    assert not any(call.get("support_nudge") for call in calls)


def test_with_mood_tracking_off_nothing_is_kept_or_used(monkeypatch):
    calls, metadata = run_chat(monkeypatch, turns=STRAIN_RUN + 1, turn_analysis=analysis(), mood_tracking=False)
    assert not any(item.get("low_mood") or item.get("affect") for item in metadata)
    assert not any(call.get("support_nudge") for call in calls)


def test_journaling_is_never_redirected(monkeypatch):
    calls, metadata = run_chat(
        monkeypatch, turns=STRAIN_RUN + 1, turn_analysis=analysis(), session_type=SessionType.JOURNAL
    )
    assert not any(call.get("support_nudge") for call in calls)


def test_caregiver_strain_keeps_the_caregiver_wording(monkeypatch):
    calls, metadata = run_chat(
        monkeypatch,
        turns=STRAIN_RUN,
        turn_analysis=analysis(subject=Subject.CARE_RECIPIENT, affect=Affect.TIRED),
        profile={"caregiver_role": "caregiver", "care_recipient_relationship": "parent"},
    )
    assert calls[-1]["support_nudge"] and calls[-1]["support_kind"] == SupportKind.CAREGIVER
    assert metadata[-1]["support_kind"] == "caregiver"
