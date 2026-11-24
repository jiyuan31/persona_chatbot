"""Mood for caregivers and for everyone else, including the check-in mood buttons.

Every user's mood is noted in saved conversations, and a run of low turns
leads to a support offer: caregiver wording for a caregiver worn out by
caregiving, general wording for anyone else (backend/gmmar/caregiving.py).
After a caregiver check-in question, the interface offers "Doing okay",
"Tired" and "Struggling" (frontend-next/lib/caregiving.ts). The tapped mood
is sent as ChatRequest.check_in_mood and takes the place of the inferred mood
when deciding whether the turn was strained. Only caregivers see the
buttons, so the backend ignores the field for anyone else.
"""

import asyncio

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.database.base import Base
from backend.gmmar.caregiving import (
    CHECK_IN_MOODS,
    STRAIN_RUN,
    SupportKind,
    care_turns_in_a_row,
    is_caregiver_profile,
    is_strained_check_in_mood,
)
from backend.gmmar.models import Affect, GMMARStage, Subject, TurnAnalysis, UserIntent
from backend.safety.models import SafetyAssessment, SafetyCategory, SafetyLevel
from backend.schemas import ChatRequest, ChatResponse
from backend.user_profile.definition import get_profile_defaults

CAREGIVER = {
    **get_profile_defaults(),
    "caregiver_role": "caregiver",
    "care_recipient_relationship": "parent",
}
# Someone who is not a caregiver ("Myself").
OTHER_USER = {**get_profile_defaults(), "caregiver_role": "self"}


def analysis(subject, affect):
    return TurnAnalysis(
        intent=UserIntent.EMOTIONAL_DISCLOSURE,
        subject=subject,
        affect=affect,
        concise_reason="test",
    )


def test_which_tapped_moods_count_as_strain():
    assert CHECK_IN_MOODS == ("okay", "tired", "struggling")
    assert not is_strained_check_in_mood("okay")
    assert is_strained_check_in_mood("tired")
    assert is_strained_check_in_mood("struggling")


def test_who_is_a_caregiver():
    assert is_caregiver_profile(CAREGIVER)
    assert is_caregiver_profile({"caregiver_role": "both"})
    assert not is_caregiver_profile(OTHER_USER)
    assert not is_caregiver_profile(None)


def run_turns(
    monkeypatch, turns, *, profile=CAREGIVER, mood_tracking=True, check_in_replies=(), new_conversation_at=()
):
    """Each turn: (message, check_in_mood, the analysis the model returns),
    optionally followed by the mood source ("check_in" when left out).

    Returns the chat responses and the keyword arguments each reply was
    generated with (for the support offer and its wording). The replies
    numbered in ``check_in_replies`` (from 0) report a check-in question.
    The turns numbered in ``new_conversation_at`` start a new saved
    conversation.
    """
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    import backend.main as main

    analyses = iter([turn[2] for turn in turns])
    calls = []

    class FakeSafetyService:
        async def assess(self, **_):
            return SafetyAssessment(level=SafetyLevel.NONE, category=SafetyCategory.NONE, source="test")

    async def analyze_turn(**_):
        return next(analyses)

    async def respond(**kwargs):
        calls.append(kwargs)
        result = await kwargs["early_analysis"]
        # As the orchestrator does with a tapped mood.
        if kwargs.get("chosen_affect") is not None:
            result = result.model_copy(update={"affect": kwargs["chosen_affect"]})
        return ChatResponse(
            message="Thank you for telling me.",
            gmmar_stage=GMMARStage.MIRROR,
            subject=result.subject.value,
            affect=result.affect.value,
            # As the orchestrator reports a support offer it asked.
            support_form="offer" if kwargs.get("support_nudge") else None,
            caregiver_check_in="question" if len(calls) - 1 in check_in_replies else None,
        )

    async def search(**_):
        return []

    async def get_persona(_user_id, session=None):
        return {"values": {}, "onboarding_completed": True}

    async def get_avatar(_user_id, session=None):
        return {"source": "none"}

    async def get_profile(_user_id):
        return {"values": profile}

    async def no_summary(**_kwargs):
        return None

    async def memory_disabled(**_kwargs):
        return False

    async def mood_setting(**_kwargs):
        return mood_tracking

    monkeypatch.setattr(main.persona_repository, "get_by_user", get_persona)
    monkeypatch.setattr(main.avatar_repository, "get_by_user", get_avatar)
    monkeypatch.setattr(main.user_profile_repository, "get_by_user", get_profile)
    monkeypatch.setattr(main.conversation_summary_repository, "get", no_summary)
    monkeypatch.setattr(main.memory_repository, "is_enabled", memory_disabled)
    monkeypatch.setattr(main.memory_repository, "is_mood_tracking_enabled", mood_setting)
    monkeypatch.setattr(main.chatbot_service, "analyze_turn", analyze_turn)
    monkeypatch.setattr(main.chatbot_service, "respond", respond)
    monkeypatch.setattr(main.knowledge_service, "search", search)
    monkeypatch.setattr(main, "safety_service", FakeSafetyService())

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        responses = []
        try:
            async with sessions() as session:
                async with session.begin():
                    await main.conversation_repository.create(
                        session=session,
                        user_id="user",
                        conversation_id="mood-conversation",
                    )
                conversation_id = "mood-conversation"
                for index, turn in enumerate(turns):
                    if index in new_conversation_at:
                        conversation_id = f"mood-conversation-{index}"
                        async with session.begin():
                            await main.conversation_repository.create(
                                session=session, user_id="user", conversation_id=conversation_id
                            )
                    message, mood = turn[0], turn[1]
                    # An optional fourth item: where the mood button was.
                    source = turn[3] if len(turn) > 3 else "check_in"
                    responses.append(
                        await main.chat(
                            ChatRequest(
                                conversation_id=conversation_id,
                                message=message,
                                check_in_mood=mood,
                                mood_source=source,
                            ),
                            user_id="user",
                            session=session,
                        )
                    )
        finally:
            await engine.dispose()
        return responses

    return asyncio.run(run()), calls


def replies(responses):
    return [response.assistant_message.metadata for response in responses]


# --- both kinds of user ---------------------------------------------------------------

LOW_ABOUT_SELF = ("I've been feeling really down lately.", None, analysis(Subject.SELF, Affect.SAD))


@pytest.mark.parametrize("profile", [CAREGIVER, OTHER_USER], ids=["caregiver", "other user"])
def test_everyones_mood_is_noted_and_a_low_turn_is_marked(monkeypatch, profile):
    responses, _ = run_turns(monkeypatch, [LOW_ABOUT_SELF], profile=profile)
    reply = replies(responses)[0]
    assert reply["affect"] == "sad"
    assert reply["low_mood"] is True
    # Feeling low about oneself is not caregiver strain, even for a caregiver.
    assert "caregiver_strain" not in reply


@pytest.mark.parametrize("profile", [CAREGIVER, OTHER_USER], ids=["caregiver", "other user"])
def test_with_mood_tracking_off_no_mood_is_kept_for_anyone(monkeypatch, profile):
    responses, calls = run_turns(
        monkeypatch,
        [LOW_ABOUT_SELF] * STRAIN_RUN + [("I’m struggling.", "struggling", analysis(Subject.SELF, Affect.SAD))],
        profile=profile,
        mood_tracking=False,
    )
    for reply in replies(responses):
        for key in ("affect", "low_mood", "caregiver_strain", "self_reported_mood", "support_nudge"):
            assert key not in reply
    assert not any(call.get("support_nudge") for call in calls)


def test_a_low_run_offers_support_in_general_words_to_someone_who_is_not_a_caregiver(monkeypatch):
    responses, calls = run_turns(monkeypatch, [LOW_ABOUT_SELF] * STRAIN_RUN, profile=OTHER_USER)
    assert [bool(call.get("support_nudge")) for call in calls] == [False] * (STRAIN_RUN - 1) + [True]
    assert calls[-1]["support_kind"] == SupportKind.WELLBEING
    assert replies(responses)[-1]["support_kind"] == "wellbeing"
    assert not any(reply.get("caregiver_strain") for reply in replies(responses))


def test_a_strained_caregiving_run_offers_support_in_caregiver_words(monkeypatch):
    worn_out = ("Mum was up all night again.", None, analysis(Subject.CARE_RECIPIENT, Affect.TIRED))
    responses, calls = run_turns(monkeypatch, [worn_out] * STRAIN_RUN, profile=CAREGIVER)
    assert all(reply["caregiver_strain"] is True for reply in replies(responses))
    assert [bool(call.get("support_nudge")) for call in calls] == [False] * (STRAIN_RUN - 1) + [True]
    assert calls[-1]["support_kind"] == SupportKind.CAREGIVER
    assert replies(responses)[-1]["support_kind"] == "caregiver"


# --- the check-in mood buttons (caregivers only) ---------------------------------------

def test_a_tapped_mood_decides_strain_over_the_inferred_one(monkeypatch):
    responses, _ = run_turns(
        monkeypatch,
        [
            # The analysis guesses a tired tone, but the caregiver says they are okay.
            ("I’m doing okay.", "okay", analysis(Subject.CARE_RECIPIENT, Affect.TIRED)),
            # The analysis hears nothing strained, but the caregiver says they are struggling.
            ("I’m struggling.", "struggling", analysis(Subject.SELF, Affect.NEUTRAL)),
            # A typed message is judged from the analysis, as before.
            ("Mum slept badly and I'm worn out.", None, analysis(Subject.CARE_RECIPIENT, Affect.TIRED)),
        ],
    )
    metadata = replies(responses)
    users = [response.user_message.metadata or {} for response in responses]

    assert [reply.get("caregiver_strain", False) for reply in metadata] == [False, True, True]
    assert [reply.get("self_reported_mood") for reply in metadata] == ["okay", "struggling", None]
    # The reply is written from the tapped mood (the fake reply reports the mood
    # of the analysis it was given); the analysis's guess is kept beside it.
    assert [reply.get("affect") for reply in metadata] == ["neutral", "sad", "tired"]
    assert [reply.get("inferred_affect") for reply in metadata] == ["tired", "neutral", None]
    # The button press is marked on the user's message, so it is not offered for editing.
    assert [user.get("check_in_mood") for user in users] == ["okay", "struggling", None]


def test_tapping_struggling_repeatedly_offers_caregiver_support(monkeypatch):
    tapped = ("I’m struggling.", "struggling", analysis(Subject.SELF, Affect.NEUTRAL))
    responses, calls = run_turns(monkeypatch, [tapped] * STRAIN_RUN)
    assert [bool(call.get("support_nudge")) for call in calls] == [False] * (STRAIN_RUN - 1) + [True]
    assert calls[-1]["support_kind"] == SupportKind.CAREGIVER


def test_doing_okay_breaks_a_strained_run(monkeypatch):
    worn_out = ("Mum was up all night again.", None, analysis(Subject.CARE_RECIPIENT, Affect.TIRED))
    okay = ("I’m doing okay.", "okay", analysis(Subject.CARE_RECIPIENT, Affect.TIRED))
    responses, calls = run_turns(monkeypatch, [worn_out, worn_out, okay, worn_out])
    assert [reply.get("caregiver_strain", False) for reply in replies(responses)] == [True, True, False, True]
    # Three strained turns, but never three in a row, and fewer than six in a week.
    assert not any(call.get("support_nudge") for call in calls)


def test_a_check_in_mood_from_someone_who_is_not_a_caregiver_is_ignored(monkeypatch):
    responses, _ = run_turns(
        monkeypatch,
        [("I’m struggling.", "struggling", analysis(Subject.SELF, Affect.NEUTRAL))],
        profile=OTHER_USER,
    )
    reply = replies(responses)[0]
    # Judged from the analysis (neutral), as any typed message would be.
    assert "low_mood" not in reply
    assert "self_reported_mood" not in reply
    assert "check_in_mood" not in (responses[0].user_message.metadata or {})


# --- at most one check-in a day, across conversations ----------------------------------

def test_after_a_check_in_the_next_replies_are_told_not_to_check_in(monkeypatch):
    care = ("Mum skipped lunch again.", None, analysis(Subject.CARE_RECIPIENT, Affect.NEUTRAL))
    _, calls = run_turns(monkeypatch, [care, care, care], check_in_replies={0})
    assert [call["check_in_allowed"] for call in calls] == [True, False, False]


def test_care_only_turns_in_short_conversations_add_up(monkeypatch):
    """Two turns about mum in one conversation and one in the next: the third
    reply is planned with two earlier care turns behind it, so it checks in
    (previously each new conversation started the count again)."""
    care = ("Mum skipped lunch again.", None, analysis(Subject.CARE_RECIPIENT, Affect.NEUTRAL))
    _, calls = run_turns(monkeypatch, [care, care, care], new_conversation_at={2})
    assert [call["care_turns"] for call in calls] == [0, 1, 2]


def test_a_turn_about_the_caregiver_ends_the_run_across_conversations(monkeypatch):
    care = ("Mum skipped lunch again.", None, analysis(Subject.CARE_RECIPIENT, Affect.NEUTRAL))
    own = ("I'm exhausted myself.", None, analysis(Subject.SELF, Affect.TIRED))
    _, calls = run_turns(monkeypatch, [care, own, care, care], new_conversation_at={2})
    assert [call["care_turns"] for call in calls] == [0, 1, 0, 1]


def test_how_many_care_turns_in_a_row():
    def reply(subject=None, **extra):
        return {**({"subject": subject} if subject else {}), **extra}

    care, own, both, unclear = reply("care_recipient"), reply("self"), reply("both"), reply("unclear")
    # Newest first. Unclear turns, reply buttons and failed analyses are skipped.
    assert care_turns_in_a_row([care, unclear, care, reply("self", interaction="keep_talking"), care]) == 3
    assert care_turns_in_a_row([care, reply("self", analysis_unavailable=True), care]) == 2
    # The caregiver's own wellbeing came up, or they were just checked on: the run ends.
    assert care_turns_in_a_row([care, own, care, care]) == 1
    assert care_turns_in_a_row([care, both, care]) == 1
    assert care_turns_in_a_row([care, reply("care_recipient", caregiver_check_in="question"), care]) == 1
    assert care_turns_in_a_row([care, reply("care_recipient", support_form="offer"), care]) == 1
    assert care_turns_in_a_row([reply(greeting=True), care]) == 1
    assert care_turns_in_a_row([]) == 0


def test_someone_who_is_not_a_caregiver_is_never_looked_up(monkeypatch):
    plain = ("I planted tomatoes today.", None, analysis(Subject.SELF, Affect.NEUTRAL))
    _, calls = run_turns(monkeypatch, [plain], profile=OTHER_USER)
    assert calls[0]["check_in_allowed"] is True
    assert calls[0]["care_turns"] is None


def test_the_last_check_in_is_found_across_saved_conversations_only():
    from datetime import UTC, datetime, timedelta

    from backend.conversation.privacy import ConversationPrivacyMode
    from backend.conversation.repository import ConversationRepository

    repository = ConversationRepository()

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with sessions() as session:
                async with session.begin():
                    await repository.ensure_user(session=session, user_id="user")
                    for conversation_id, mode in (
                        ("saved", ConversationPrivacyMode.SAVED),
                        ("private", ConversationPrivacyMode.EPHEMERAL),
                    ):
                        await repository.create(
                            session=session, user_id="user", conversation_id=conversation_id, privacy_mode=mode
                        )
                    await repository.append(
                        session=session,
                        user_id="user",
                        conversation_id="private",
                        role="assistant",
                        content="How are you holding up?",
                        metadata={"caregiver_check_in": "question"},
                    )
                since = datetime.now(UTC) - timedelta(hours=20)
                async with session.begin():
                    # A private session's check-in is not counted.
                    only_private = await repository.last_check_in_at(session=session, user_id="user", since=since)
                async with session.begin():
                    await repository.append(
                        session=session,
                        user_id="user",
                        conversation_id="saved",
                        role="assistant",
                        content="Would you like to talk about getting a break?",
                        metadata={"support_form": "offer"},
                    )
                async with session.begin():
                    found = await repository.last_check_in_at(session=session, user_id="user", since=since)
                    later = await repository.last_check_in_at(
                        session=session, user_id="user", since=datetime.now(UTC) + timedelta(minutes=1)
                    )
                return only_private, found, later
        finally:
            await engine.dispose()

    only_private, found, later = asyncio.run(run())
    assert only_private is None
    # Support raised in a check-in's place counts too.
    assert found is not None
    # Nothing within the window: the wait is over.
    assert later is None


# --- the greeting's mood buttons (everyone) -------------------------------------------

@pytest.mark.parametrize("profile", [CAREGIVER, OTHER_USER], ids=["caregiver", "other user"])
def test_a_greeting_tap_is_kept_for_anyone_and_counts_toward_low_mood(monkeypatch, profile):
    responses, _ = run_turns(
        monkeypatch,
        [
            ("I’m tired.", "tired", analysis(Subject.SELF, Affect.NEUTRAL), "greeting"),
            ("I’m doing okay.", "okay", analysis(Subject.SELF, Affect.SAD), "greeting"),
        ],
        profile=profile,
    )
    tired, okay = replies(responses)
    # The chosen mood wins over the guess, in both directions.
    assert tired["low_mood"] is True and "low_mood" not in okay
    assert [tired["self_reported_mood"], okay["self_reported_mood"]] == ["tired", "okay"]
    assert [tired["affect"], okay["affect"]] == ["tired", "neutral"]
    assert [tired["inferred_affect"], okay["inferred_affect"]] == ["neutral", "sad"]
    assert tired["self_reported_mood_source"] == "greeting"
    # A greeting answer is about the user's own day, never caregiver strain.
    assert "caregiver_strain" not in tired
    user = responses[0].user_message.metadata
    assert user["check_in_mood"] == "tired" and user["mood_source"] == "greeting"


def test_a_welcome_back_tap_counts_like_the_greeting_and_is_answered_as_one(monkeypatch):
    # An older conversation reopened on a later day: the card above the
    # message box asks the greeting's question (frontend-next/lib/moodGreeting.ts).
    from backend.conversation.greeting import WELCOME_BACK_QUESTION

    responses, calls = run_turns(
        monkeypatch,
        [
            ("My garden is full of tomatoes this year.", None, analysis(Subject.SELF, Affect.NEUTRAL)),
            ("I’m tired.", "tired", analysis(Subject.SELF, Affect.NEUTRAL), "welcome_back"),
        ],
        profile=OTHER_USER,
    )
    tapped = replies(responses)[1]
    assert tapped["self_reported_mood"] == "tired" and tapped["low_mood"] is True
    assert tapped["self_reported_mood_source"] == "greeting"
    user = responses[1].user_message.metadata
    assert user["check_in_mood"] == "tired" and user["mood_source"] == "welcome_back"
    # The reply reads "I'm tired." as the answer to the card's question, not
    # to the old topic; the question itself is not saved.
    history = [(turn.role, turn.text) for turn in calls[1]["recent_history"]]
    assert history[-1] == ("model", WELCOME_BACK_QUESTION)
    assert ("model", WELCOME_BACK_QUESTION) not in [(t.role, t.text) for t in calls[0]["recent_history"]]


@pytest.mark.parametrize("profile", [CAREGIVER, OTHER_USER], ids=["caregiver", "other user"])
def test_a_tap_on_the_new_conversation_card_counts_like_the_greeting(monkeypatch, profile):
    # A new conversation whose greeting asked something else (Information,
    # Planning, "Help caring for someone"): the day's question comes on a card
    # under it (frontend-next/lib/moodGreeting.ts, checkInCard).
    from backend.conversation.greeting import NEW_CONVERSATION_CHECK_IN_QUESTION

    responses, calls = run_turns(
        monkeypatch,
        [("I’m struggling.", "struggling", analysis(Subject.SELF, Affect.NEUTRAL), "new_conversation")],
        profile=profile,
    )
    tapped = replies(responses)[0]
    assert tapped["self_reported_mood"] == "struggling" and tapped["low_mood"] is True
    assert tapped["self_reported_mood_source"] == "greeting"
    # About the user's own day, so never caregiver strain, even for a caregiver.
    assert "caregiver_strain" not in tapped
    user = responses[0].user_message.metadata
    assert user["check_in_mood"] == "struggling" and user["mood_source"] == "new_conversation"
    assert [(t.role, t.text) for t in calls[0]["recent_history"]][-1] == ("model", NEW_CONVERSATION_CHECK_IN_QUESTION)


def test_a_card_tap_with_mood_tracking_off_keeps_nothing(monkeypatch):
    # The card is not shown with Mood tracking off; an old tab could still send one.
    responses, _ = run_turns(
        monkeypatch,
        [("I’m tired.", "tired", analysis(Subject.SELF, Affect.NEUTRAL), "welcome_back")],
        profile=OTHER_USER,
        mood_tracking=False,
    )
    reply = replies(responses)[0]
    assert not {"self_reported_mood", "self_reported_mood_source", "affect", "low_mood"} & set(reply)


def test_a_greeting_tap_adds_no_question_to_the_history(monkeypatch):
    from backend.conversation.greeting import WELCOME_BACK_QUESTION

    _, calls = run_turns(
        monkeypatch, [("I’m tired.", "tired", analysis(Subject.SELF, Affect.NEUTRAL), "greeting")], profile=OTHER_USER
    )
    assert all(turn.text != WELCOME_BACK_QUESTION for turn in calls[0]["recent_history"])


def test_greeting_taps_lead_to_support_in_general_words(monkeypatch):
    tapped = ("I’m struggling.", "struggling", analysis(Subject.SELF, Affect.NEUTRAL), "greeting")
    responses, calls = run_turns(monkeypatch, [tapped] * STRAIN_RUN, profile=OTHER_USER)
    assert [bool(call.get("support_nudge")) for call in calls] == [False] * (STRAIN_RUN - 1) + [True]
    assert calls[-1]["support_kind"] == SupportKind.WELLBEING


def test_a_check_in_tap_is_marked_as_one(monkeypatch):
    responses, _ = run_turns(monkeypatch, [("I’m tired.", "tired", analysis(Subject.SELF, Affect.NEUTRAL))])
    assert replies(responses)[0]["self_reported_mood_source"] == "check_in"
    assert "mood_source" not in responses[0].user_message.metadata
