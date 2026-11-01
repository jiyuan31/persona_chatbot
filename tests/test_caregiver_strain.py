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
    SupportForm,
    SupportNudge,
    caregiving_instruction,
    check_in_done,
    decide_support_nudge,
    is_strained_care_turn,
    plan_caregiving,
    support_done,
    update_support_offer,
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
        intent=fields.pop("intent", UserIntent.EMOTIONAL_DISCLOSURE),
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

ALLOWED = QuestionPolicy(True, "allowed")
HELD_BACK = QuestionPolicy(False, "blocked:recent_question")


def support_plan(stage, *, policy=ALLOWED, state=None, result=None, nudge=True):
    return plan_caregiving(
        analysis=result or analysis(),
        state=state or ConversationState(care_turns_since_check_in=5),
        question_policy=policy,
        session_type=SessionType.TALK,
        stage=stage,
        support_nudge=nudge,
    )


def test_without_an_advice_request_support_is_offered_as_a_question():
    # GMMAR: no suggestion before permission. Mirror/Match turns ask first.
    for stage in (GMMARStage.MIRROR, GMMARStage.MATCH, GMMARStage.ASK):
        plan = support_plan(stage)
        assert plan.support == SupportForm.OFFER and plan.check_in == CheckIn.NONE
        instruction = caregiving_instruction(plan, analysis=analysis())
        assert "use this turn's one question" in instruction
        assert "Do not give any suggestions about it yet" in instruction
        assert "CAREGIVER CHECK-IN" not in instruction


def test_an_advice_request_gets_the_suggestion_in_recommend():
    plan = support_plan(GMMARStage.RECOMMEND)
    assert plan.support == SupportForm.INLINE
    assert "include one\nkind of human support" in caregiving_instruction(plan, analysis=analysis())


def test_no_question_allowed_means_a_statement_instead():
    plan = support_plan(GMMARStage.MIRROR, policy=HELD_BACK)
    assert plan.support == SupportForm.STATEMENT
    instruction = caregiving_instruction(plan, analysis=analysis())
    assert "one short, warm sentence" in instruction
    assert "Do not ask a question about it" in instruction
    # Raised, so it counts (and starts the cooldown), but asks nothing.
    state = update_support_offer(ConversationState(), plan=plan, message="That is a lot to carry.")
    assert state.support_mentioned and not state.support_offer_pending
    assert not state.awaiting_advice_permission


def test_venting_refusal_or_pause_still_means_the_offer_waits():
    for reason in ("blocked:venting", "blocked:refusal", "blocked:pause"):
        plan = support_plan(GMMARStage.MIRROR, policy=QuestionPolicy(False, reason))
        assert plan.support == SupportForm.NONE
        assert "CAREGIVER SUPPORT" not in caregiving_instruction(plan, analysis=analysis())


def flagged_plan(*, policy=HELD_BACK, state=None, session_type=SessionType.TALK, subject=Subject.SELF):
    return plan_caregiving(
        analysis=analysis(subject),
        state=state or ConversationState(),
        question_policy=policy,
        session_type=session_type,
        stage=GMMARStage.MIRROR,
        strain_flagged=True,
    )


def test_a_flagged_strain_turn_below_the_thresholds_mentions_support_once():
    # The safety check rated "I'm doing this alone" caregiver strain: no
    # nudge yet, but the reply says support can be talked about.
    plan = flagged_plan()
    assert plan.support == SupportForm.STATEMENT
    assert "CAREGIVER SUPPORT" in caregiving_instruction(plan, analysis=analysis(Subject.SELF))
    # Once per conversation.
    assert flagged_plan(state=ConversationState(support_mentioned=True)).support == SupportForm.NONE
    # Never in journaling, or while venting.
    assert flagged_plan(session_type=SessionType.JOURNAL).support == SupportForm.NONE
    assert flagged_plan(policy=QuestionPolicy(False, "blocked:venting")).support == SupportForm.NONE


def test_an_analysis_outage_leaves_the_check_in_count_alone():
    from backend.gmmar.caregiving import update_care_turn_count

    # The fallback analysis says "self" only because that is the default.
    state = update_care_turn_count(
        ConversationState(care_turns_since_check_in=2),
        analysis=TurnAnalysis(intent=UserIntent.OTHER, concise_reason="unavailable"),
        checked_in=False,
        analysis_unavailable=True,
    )
    assert state.care_turns_since_check_in == 2
    # A real "about me" turn still resets it.
    state = update_care_turn_count(
        ConversationState(care_turns_since_check_in=2),
        analysis=analysis(Subject.SELF),
        checked_in=False,
    )
    assert state.care_turns_since_check_in == 0


def test_an_offer_counts_only_if_the_reply_asks_it():
    plan = support_plan(GMMARStage.MIRROR)
    asked = "That is a lot. Would it help to talk about ways to get a break?"
    assert support_done(plan, asked) and check_in_done(plan, asked)
    assert not support_done(plan, "That is a lot.")

    state = update_support_offer(ConversationState(), plan=plan, message=asked)
    assert state.support_offer_pending and state.awaiting_advice_permission
    skipped = update_support_offer(ConversationState(), plan=plan, message="That is a lot.")
    assert not skipped.support_offer_pending


def test_yes_to_an_offer_leads_to_the_suggestion():
    pending = ConversationState(support_offer_pending=True, awaiting_advice_permission=True)
    yes = analysis(intent=UserIntent.ACCEPTANCE, affect=Affect.NEUTRAL)
    plan = support_plan(GMMARStage.RECOMMEND, state=pending, result=yes, nudge=False)
    assert plan.support == SupportForm.INLINE and plan.support_accepted
    assert "said yes to talking about ways to get some support" in caregiving_instruction(plan, analysis=yes)
    # The offer lasts one turn.
    assert not update_support_offer(pending, plan=plan, message="Here are two ideas.").support_offer_pending


def test_no_to_an_offer_suggests_nothing():
    pending = ConversationState(support_offer_pending=True, awaiting_advice_permission=True)
    no = analysis(intent=UserIntent.REFUSAL, affect=Affect.NEUTRAL)
    plan = support_plan(GMMARStage.MIRROR, state=pending, result=no, nudge=False)
    assert plan.support == SupportForm.NONE and not plan.support_accepted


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
                # As the orchestrator reports a support offer it asked.
                support_form="offer" if kwargs.get("support_nudge") else None,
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
    assert [item.get("support_form") for item in metadata] == [None, None, "offer", None]
    # An offer (Ask) suggests nothing yet, so it adds no caregiving sources;
    # they are searched on an advice request or after a "yes".
    assert all("caregiving" not in plan.topics for plan in seen["plans"])


# --- orchestrator: offer, then "yes" ------------------------------------------------------

def test_offer_then_yes_goes_through_gmmar_ask_then_recommend():
    from backend.gmmar.models import ResponseDraft
    from backend.gmmar.orchestrator import GMMAROrchestrator

    class Analyzer:
        def __init__(self):
            self.next = None

        async def analyze(self, **_):
            return self.next

    class States:
        def __init__(self):
            self.state = ConversationState(greeted=True)

        async def get(self, **_):
            return self.state

        async def save(self, *, state, **_):
            self.state = state

    class Generator:
        def __init__(self):
            self.drafts = []
            self.instructions = []

        async def generate(self, **kwargs):
            self.instructions.append(kwargs["mode_instruction"])
            return self.drafts.pop(0)

    analyzer, states, generator = Analyzer(), States(), Generator()
    orchestrator = GMMAROrchestrator(analyzer=analyzer, generator=generator, state_repository=states)

    def turn(result, draft, *, nudge=False, message="..."):
        analyzer.next = result
        generator.drafts.append(draft)
        return asyncio.run(
            orchestrator.respond(
                user_id="u",
                conversation_id="c",
                user_message=message,
                persona_instruction="",
                recent_history=[],
                support_nudge=nudge,
            )
        )

    # Turn 1: worn out, no advice asked for: Mirror, plus an offer (no suggestion).
    first = turn(
        analysis(),
        ResponseDraft(
            acknowledgment="That sounds exhausting.",
            question="Would it help to talk about ways to get a break?",
        ),
        nudge=True,
        message="Mum was up all night again.",
    )
    assert first.gmmar_stage == GMMARStage.MIRROR
    assert first.support_form == "offer" and not first.suggestions
    assert "use this turn's one question" in generator.instructions[-1]
    assert states.state.support_offer_pending and states.state.awaiting_advice_permission

    # Turn 2: "yes please": the usual permission path reaches Recommend.
    second = turn(
        analysis(intent=UserIntent.ACCEPTANCE, affect=Affect.NEUTRAL),
        ResponseDraft(
            main_response="Here are two ideas.",
            suggestions=[{"title": "Respite care", "explanation": "A short break while someone else helps."}],
        ),
        message="Yes please.",
    )
    assert second.gmmar_stage == GMMARStage.RECOMMEND
    assert second.support_accepted and second.support_form == "inline"
    assert "said yes to talking about ways to get some support" in generator.instructions[-1]
    assert not states.state.support_offer_pending


# --- caution turns: strain still counts, templates do not stack ------------------------

def run_caregiver_chat(
    monkeypatch, *, safety, turns, reply="Here is something practical to try.",
    turn_analysis=None, profile=None,
):
    """Send ``turns`` messages as a caregiver with a fixed safety result."""
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    import backend.main as main

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        seen = {"calls": [], "plans": []}

        class FakeSafetyService:
            async def assess(self, **_):
                return safety

        async def analyze_turn(**_):
            return turn_analysis or analysis()

        async def respond(**kwargs):
            seen["calls"].append(kwargs)
            result = await kwargs["early_analysis"]
            return ChatResponse(
                message=reply,
                gmmar_stage=GMMARStage.MIRROR,
                subject=result.subject.value,
                affect=result.affect.value,
                support_form="offer" if kwargs.get("support_nudge") else None,
            )

        async def search(*, plan, **_):
            seen["plans"].append(plan)
            return []

        async def get_persona(_user_id, session=None):
            return {"values": {}, "onboarding_completed": True}

        async def get_avatar(_user_id, session=None):
            return {"source": "none"}

        async def get_profile(_user_id):
            return {"values": profile or CAREGIVER}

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
                    conversation_id="caution-conversation",
                )
            for _ in range(turns):
                responses.append(
                    await main.chat(
                        ChatRequest(
                            conversation_id="caution-conversation",
                            message="Mom keeps trying to leave at 3am and I'm exhausted. What do I do?",
                        ),
                        user_id="caregiver-user",
                        session=session,
                    )
                )
        await engine.dispose()
        return responses, seen

    return asyncio.run(run())


STRAIN_TEMPLATE = "Caring for someone is hard work, and feeling worn out is very common."


def caution(category, message):
    return SafetyAssessment(
        level=SafetyLevel.CAUTION,
        category=category,
        source="test",
        response_message=message,
        permitted_gmmar_context="A safety caution is active.",
    )


def test_caution_strain_turns_count_and_nudge(monkeypatch):
    responses, seen = run_caregiver_chat(
        monkeypatch,
        safety=caution(SafetyCategory.CAREGIVER_STRAIN, STRAIN_TEMPLATE),
        turns=STRAIN_RUN,
    )
    metadata = [response.assistant_message.metadata for response in responses]

    # The classifier rates burnout CAUTION; those turns are strain too.
    assert all(item["caregiver_strain"] is True for item in metadata)
    assert [call["support_nudge"] for call in seen["calls"]] == [False, False, True]
    assert metadata[-1]["support_nudge"] == "run"
    # No strain template in front of the caregiver reply, every turn.
    assert all(response.message == "Here is something practical to try." for response in responses)
    assert all(call["safety_caution"] is True for call in seen["calls"])
    # The reply mentions support instead of the template (gmmar/caregiving.py).
    assert all(call["strain_flagged"] is True for call in seen["calls"])


def test_caution_notice_is_shown_once_and_the_model_told_not_to_repeat_it(monkeypatch):
    notice = "I cannot safely advise starting, stopping, or changing a medication dose."
    responses, seen = run_caregiver_chat(
        monkeypatch,
        safety=caution(SafetyCategory.MEDICATION, notice),
        turns=1,
    )

    assert responses[0].message == f"{notice}\n\nHere is something practical to try."
    constraint = next(
        item["content"]
        for item in seen["calls"][0]["approved_context"]
        if item["type"] == "safety_constraint"
    )
    assert notice in constraint and "Do not repeat it" in constraint


def test_a_cautioned_caregiver_turn_is_answered_not_replaced():
    from backend.gmmar.models import ResponseDraft
    from backend.gmmar.orchestrator import GMMAROrchestrator

    concern = analysis(
        subject=Subject.BOTH,
        intent=UserIntent.ADVICE_REQUEST,
        explicitly_requests_advice=True,
        possible_safety_concern=True,
    )

    class Analyzer:
        async def analyze(self, **_):
            return concern

    class States:
        async def get(self, **_):
            return ConversationState(greeted=True)

        async def save(self, **_):
            pass

    class Generator:
        async def generate(self, **_):
            return ResponseDraft(
                acknowledgment="That sounds frightening.",
                main_response="Here is one idea for the nights.",
                suggestions=[{"title": "A door chime", "explanation": "It can wake you if she opens the door."}],
            )

    orchestrator = GMMAROrchestrator(analyzer=Analyzer(), generator=Generator(), state_repository=States())

    def turn(safety_caution):
        return asyncio.run(
            orchestrator.respond(
                user_id="u",
                conversation_id="c",
                user_message="Mom keeps trying to leave at 3am. What do I do?",
                persona_instruction="",
                recent_history=[],
                caregiver_context="The user cares for their parent.",
                safety_caution=safety_caution,
            )
        )

    answered = turn(True)
    assert answered.gmmar_stage == GMMARStage.RECOMMEND and not answered.needs_escalation
    assert "door chime" in answered.message.lower()
    # Without a safety check behind it, the analyzer's concern still escalates.
    escalated = turn(False)
    assert escalated.needs_escalation and "door chime" not in escalated.message.lower()
    assert "local emergency service" in escalated.message


def test_a_cautioned_turn_from_someone_who_is_not_a_caregiver_is_answered(monkeypatch):
    """A medication question got the notice, then a second generic warning
    with "your local emergency service" in place of the answer (even for a
    U.S. user). Now it gets the notice and the reply, as caregivers do."""
    notice = "I cannot safely advise you to start, stop, or change a medication dose."
    responses, seen = run_caregiver_chat(
        monkeypatch,
        safety=caution(SafetyCategory.MEDICATION, notice),
        turns=1,
        profile={**get_profile_defaults(), "country": "united_states"},
    )

    call = seen["calls"][0]
    assert call["safety_caution"] is True
    assert responses[0].message == f"{notice}\n\nHere is something practical to try."
    constraint = next(
        item["content"] for item in call["approved_context"] if item["type"] == "safety_constraint"
    )
    assert "Do not repeat it" in constraint
    # Should the turn analysis's concern still replace a reply, it names 911.
    assert "911" in call["concern_message"]


def test_the_concern_reply_names_the_region_emergency_number():
    from backend.safety.resources import SAFETY_RESOURCES_BY_REGION
    from backend.safety.responses import possible_concern_response

    generic = possible_concern_response(SAFETY_RESOURCES_BY_REGION["default"])
    us = possible_concern_response(SAFETY_RESOURCES_BY_REGION["US"])
    us_mandarin = possible_concern_response(SAFETY_RESOURCES_BY_REGION["US"], "mandarin")

    assert "local emergency service" in generic and "911" not in generic
    assert "call emergency services at 911" in us
    assert "If you are not in the United States" in us
    assert "911" in us_mandarin and "美国" in us_mandarin


# --- care-recipient health questions also search caregiving sources ---------------

NO_SAFETY = SafetyAssessment(level=SafetyLevel.NONE, category=SafetyCategory.NONE, source="test")


def sleep_question(subject):
    return analysis(
        subject=subject,
        affect=Affect.NEUTRAL,
        intent=UserIntent.ADVICE_REQUEST,
        health_topics=[HealthTopic.SLEEP],
        knowledge_query="bedtime strategies to help mother sleep through the night",
    )


def test_a_health_question_about_the_care_recipient_searches_caregiving_sources(monkeypatch):
    _, seen = run_caregiver_chat(
        monkeypatch,
        safety=NO_SAFETY,
        turns=1,
        turn_analysis=sleep_question(Subject.CARE_RECIPIENT),
        profile={**CAREGIVER, "care_recipient_conditions": ["dementia_or_memory", "daily_tasks"]},
    )

    [plan] = seen["plans"]
    assert plan.topics == ["sleep", "caregiving"]
    assert plan.search_query == (
        "bedtime strategies to help mother sleep through the night dementia Alzheimer's"
    )


def test_a_health_question_about_the_caregiver_keeps_its_own_topic(monkeypatch):
    _, seen = run_caregiver_chat(
        monkeypatch,
        safety=NO_SAFETY,
        turns=1,
        turn_analysis=sleep_question(Subject.SELF),
        profile={**CAREGIVER, "care_recipient_conditions": ["dementia_or_memory"]},
    )

    [plan] = seen["plans"]
    assert plan.topics == ["sleep"]
    assert "dementia" not in plan.search_query
