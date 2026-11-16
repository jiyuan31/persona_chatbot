"""Caregiver mode, phase 3: replies about the person the user cares for."""

import asyncio

from backend.gmmar.caregiving import (
    CHECK_IN_AFTER_CARE_TURNS,
    CHECK_IN_MAX_WAIT_TURNS,
    CHECK_IN_REPEAT_AFTER_CARE_TURNS,
    CheckIn,
    adjust_stage_for_caregiving,
    plan_caregiving,
    update_care_turn_count,
)
from backend.gmmar.initiative import FollowUpFrequency, QuestionPolicy
from backend.gmmar.models import (
    Affect,
    ConversationState,
    GMMARStage,
    ResponseDraft,
    Subject,
    TurnAnalysis,
    UserIntent,
)
from backend.gmmar.orchestrator import GMMAROrchestrator
from backend.gmmar.session_modes import SessionType


def analysis(subject, **fields):
    return TurnAnalysis(
        intent=fields.pop("intent", UserIntent.OTHER),
        subject=subject,
        concise_reason="test",
        **fields,
    )


CARE = analysis(Subject.CARE_RECIPIENT)
WORRIED_CARE_ADVICE = analysis(
    Subject.CARE_RECIPIENT,
    intent=UserIntent.ADVICE_REQUEST,
    affect=Affect.WORRIED,
    explicitly_requests_advice=True,
)
SELF = analysis(Subject.SELF)
BOTH = analysis(Subject.BOTH, affect=Affect.TIRED)

ALLOWED = QuestionPolicy(True, "allowed")
RECENT = QuestionPolicy(False, "blocked:recent_question")
VENTING = QuestionPolicy(False, "blocked:venting")


class FakeAnalyzer:
    def __init__(self, result):
        self.result = result

    async def analyze(self, **_):
        return self.result


class FakeStates:
    def __init__(self, care_turns=0):
        self.state = ConversationState(
            greeted=True,
            advice_permission_granted=True,
            care_turns_since_check_in=care_turns,
        )
        self.saved = None

    async def get(self, **_):
        return self.state

    async def save(self, *, state, **_):
        self.saved = state


class FakeGenerator:
    def __init__(self, draft):
        self.draft = draft
        self.calls = []

    async def generate(self, **kwargs):
        self.calls.append(kwargs)
        return self.draft


def orchestrate(draft, result, *, care_turns=0, message="Mum keeps getting up at night.", **kwargs):
    generator = FakeGenerator(draft)
    states = FakeStates(care_turns)
    orchestrator = GMMAROrchestrator(
        analyzer=FakeAnalyzer(result),
        generator=generator,
        state_repository=states,
    )
    reply = asyncio.run(
        orchestrator.respond(
            user_id="u",
            conversation_id="c",
            user_message=message,
            persona_instruction="",
            recent_history=[],
            follow_up_frequency=FollowUpFrequency.OFTEN,
            **kwargs,
        )
    )
    return reply, generator.calls[0]["mode_instruction"], states.saved


# --- stage ------------------------------------------------------------------------

def test_worried_caregiver_asking_what_to_do_gets_suggestions():
    stage = adjust_stage_for_caregiving(
        GMMARStage.MIRROR,
        analysis=WORRIED_CARE_ADVICE,
        session_type=SessionType.TALK,
    )
    assert stage == GMMARStage.RECOMMEND


def test_stage_is_unchanged_without_an_advice_request_or_when_journaling():
    worried = analysis(Subject.CARE_RECIPIENT, affect=Affect.WORRIED)
    assert adjust_stage_for_caregiving(
        GMMARStage.MIRROR, analysis=worried, session_type=SessionType.TALK
    ) == GMMARStage.MIRROR
    assert adjust_stage_for_caregiving(
        GMMARStage.MIRROR, analysis=WORRIED_CARE_ADVICE, session_type=SessionType.JOURNAL
    ) == GMMARStage.MIRROR


def test_clarification_and_self_turns_are_not_promoted():
    unclear = WORRIED_CARE_ADVICE.model_copy(update={"needs_clarification": True})
    assert adjust_stage_for_caregiving(
        GMMARStage.MIRROR, analysis=unclear, session_type=SessionType.TALK
    ) == GMMARStage.MIRROR
    own = WORRIED_CARE_ADVICE.model_copy(update={"subject": Subject.SELF})
    assert adjust_stage_for_caregiving(
        GMMARStage.MIRROR, analysis=own, session_type=SessionType.TALK
    ) == GMMARStage.MIRROR


# --- check-in policy -----------------------------------------------------------------

def plan(result, *, care_turns, policy=ALLOWED, session_type=SessionType.TALK):
    return plan_caregiving(
        analysis=result,
        state=ConversationState(care_turns_since_check_in=care_turns),
        question_policy=policy,
        session_type=session_type,
    )


def test_check_in_comes_after_several_care_turns():
    before = plan(CARE, care_turns=CHECK_IN_AFTER_CARE_TURNS - 2)
    assert before.care_turn and before.check_in == CheckIn.NONE
    due = plan(CARE, care_turns=CHECK_IN_AFTER_CARE_TURNS - 1)
    assert due.check_in == CheckIn.QUESTION


def test_check_in_becomes_a_statement_when_questions_are_held_back():
    assert plan(CARE, care_turns=5, policy=RECENT).check_in == CheckIn.STATEMENT
    # "Only when needed": questions are not coming, so no point waiting.
    not_needed = QuestionPolicy(False, "blocked:not_needed")
    assert plan(CARE, care_turns=CHECK_IN_AFTER_CARE_TURNS - 1, policy=not_needed).check_in == CheckIn.STATEMENT


def test_a_due_check_in_held_back_by_pacing_waits_for_an_allowed_question():
    due = CHECK_IN_AFTER_CARE_TURNS - 1
    # Held back only because a question was asked recently: wait, no statement yet.
    for extra in range(CHECK_IN_MAX_WAIT_TURNS):
        assert plan(CARE, care_turns=due + extra, policy=RECENT).check_in == CheckIn.NONE
        # As soon as a question is allowed, the check-in asks.
        assert plan(CARE, care_turns=due + extra, policy=ALLOWED).check_in == CheckIn.QUESTION
    # After waiting that long, it becomes the statement after all.
    assert plan(CARE, care_turns=due + CHECK_IN_MAX_WAIT_TURNS, policy=RECENT).check_in == CheckIn.STATEMENT


def test_sometimes_pacing_and_the_check_in_no_longer_keep_missing_each_other():
    """Seen live: "Sometimes" allows one question in three replies, and the
    check-in is due every third care turn, so it always fell on a held-back
    turn and became a statement; the question never came."""
    state = ConversationState()
    pacing = [ALLOWED, RECENT, RECENT] * 4  # one question in three replies
    check_ins = []
    for policy in pacing:
        result = plan_caregiving(
            analysis=CARE,
            state=state,
            question_policy=policy,
            session_type=SessionType.TALK,
        )
        check_ins.append(result.check_in)
        update_care_turn_count(state, analysis=CARE, checked_in=result.check_in != CheckIn.NONE)
    assert CheckIn.QUESTION in check_ins
    assert CheckIn.STATEMENT not in check_ins


def test_a_long_care_only_conversation_checks_in_again_only_after_a_while():
    """Without the cap, twenty turns about the person cared for asked how the
    caregiver was holding up five or six times."""
    state = ConversationState()
    asked_on = []
    for turn in range(1, 21):
        result = plan_caregiving(
            analysis=CARE,
            state=state,
            question_policy=ALLOWED,
            session_type=SessionType.TALK,
        )
        if result.check_in != CheckIn.NONE:
            asked_on.append(turn)
        update_care_turn_count(state, analysis=CARE, checked_in=result.check_in != CheckIn.NONE)
    first = CHECK_IN_AFTER_CARE_TURNS
    assert asked_on == [first, first + CHECK_IN_REPEAT_AFTER_CARE_TURNS]
    assert state.check_ins_this_conversation == 2


def test_no_check_in_while_another_conversation_checked_in_recently():
    due = CHECK_IN_AFTER_CARE_TURNS - 1
    waiting = plan_caregiving(
        analysis=CARE,
        state=ConversationState(care_turns_since_check_in=due),
        question_policy=ALLOWED,
        session_type=SessionType.TALK,
        check_in_allowed=False,
    )
    assert waiting.care_turn and waiting.check_in == CheckIn.NONE
    # The count kept going, so once the wait is over the check-in comes at once.
    later = ConversationState(care_turns_since_check_in=due + 5)
    assert plan_caregiving(
        analysis=CARE, state=later, question_policy=ALLOWED, session_type=SessionType.TALK
    ).check_in == CheckIn.QUESTION


def test_the_first_check_in_of_a_conversation_comes_soon():
    assert plan(CARE, care_turns=CHECK_IN_AFTER_CARE_TURNS - 1).check_in == CheckIn.QUESTION
    later = ConversationState(care_turns_since_check_in=CHECK_IN_AFTER_CARE_TURNS - 1, check_ins_this_conversation=1)
    again = plan_caregiving(analysis=CARE, state=later, question_policy=ALLOWED, session_type=SessionType.TALK)
    assert again.check_in == CheckIn.NONE


def test_check_in_waits_while_the_user_is_venting_or_journaling():
    assert plan(CARE, care_turns=5, policy=VENTING).check_in == CheckIn.NONE
    assert plan(CARE, care_turns=5, session_type=SessionType.JOURNAL).check_in == CheckIn.NONE


def test_non_care_turns_get_no_caregiving_plan():
    assert not plan(SELF, care_turns=5).care_turn
    assert not plan(analysis(Subject.UNCLEAR), care_turns=5).care_turn


# --- orchestrator ---------------------------------------------------------------------

def test_care_turn_instruction_and_counter():
    draft = ResponseDraft(main_response="A night light by the bed can help.")
    reply, instruction, saved = orchestrate(draft, CARE)
    assert "CAREGIVING" in instruction
    assert "own doctor, nurse or pharmacist" in instruction
    assert "CAREGIVER CHECK-IN" not in instruction
    assert saved.care_turns_since_check_in == 1
    assert reply.caregiver_check_in is None


def test_self_turn_has_no_caregiving_instruction_and_resets_the_counter():
    draft = ResponseDraft(main_response="That sounds like a full day.")
    _, instruction, saved = orchestrate(draft, SELF, care_turns=2, message="I had a long day.")
    assert "CAREGIVING" not in instruction
    assert saved.care_turns_since_check_in == 0


def test_both_turn_puts_the_user_first_and_resets_the_counter():
    draft = ResponseDraft(main_response="That is a lot to carry.")
    _, instruction, saved = orchestrate(draft, BOTH, care_turns=2)
    assert "also about the user themself" in instruction
    assert saved.care_turns_since_check_in == 0


def test_due_check_in_asks_about_the_caregiver_and_is_recorded():
    draft = ResponseDraft(
        main_response="A night light by the bed can help.",
        question="And how are you holding up this week?",
    )
    reply, instruction, saved = orchestrate(
        draft, CARE, care_turns=CHECK_IN_AFTER_CARE_TURNS - 1
    )
    assert "how the user\nthemself is holding up" in instruction
    # The question names a time frame (CareMirror, Shi et al. 2026, §6.1.3).
    assert '"today" or "this\nweek"' in instruction
    assert "how are you holding up this week?" in reply.message.lower()
    assert reply.caregiver_check_in == "question"
    assert saved.care_turns_since_check_in == 0


def test_check_in_that_the_model_skipped_is_tried_again_next_turn():
    draft = ResponseDraft(main_response="A night light by the bed can help.")
    reply, _, saved = orchestrate(draft, CARE, care_turns=CHECK_IN_AFTER_CARE_TURNS - 1)
    assert reply.caregiver_check_in is None
    assert saved.care_turns_since_check_in == CHECK_IN_AFTER_CARE_TURNS


def test_worried_advice_request_about_care_recipient_is_answered():
    draft = ResponseDraft(
        acknowledgment="That sounds worrying.",
        main_response="Here are two things to try tonight.",
        suggestions=[{"title": "Night light", "explanation": "Helps her find the bathroom."}],
    )
    reply, _, _ = orchestrate(draft, WORRIED_CARE_ADVICE, message="Mum keeps getting up at night, what do I do?")
    assert reply.gmmar_stage == GMMARStage.RECOMMEND
    assert "**Night light**" in reply.message
