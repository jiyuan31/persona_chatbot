"""A user stuck on a practical problem who gets Mirror (no unasked-for
advice) is still offered help: as the reply's one question when a question
is allowed, otherwise as one sentence. Never only sympathy."""

from backend.gmmar.initiative import (
    FollowUpFrequency,
    HelpOffer,
    Interaction,
    QuestionPolicy,
    offers_suggestions,
    plan_help_offer,
)
from backend.gmmar.models import Affect, GMMARStage, ResponseDraft, TurnAnalysis, UserIntent
from backend.gmmar.session_modes import SessionType
from test_initiative import orchestrate

STUCK = TurnAnalysis(
    intent=UserIntent.EMOTIONAL_DISCLOSURE,
    affect=Affect.FRUSTRATED,
    has_practical_problem=True,
    concise_reason="test",
)
ALLOWED = QuestionPolicy(True, "allowed")
BLOCKED = QuestionPolicy(False, "blocked:recent_question")
# As seen live: "Hi there." and a reply that asked something.
ASKED = [{"role": "user", "text": "Hi there."}, {"role": "model", "text": "Hello! How has your day been?"}]
DRAFT = ResponseDraft(acknowledgment="That sounds maddening.", main_response="New phones can be stubborn.")
PHONE = "I got a new phone and I can't set up my email on it. It's driving me mad."


def plan(analysis=STUCK, stage=GMMARStage.MIRROR, policy=BLOCKED, **kwargs):
    return plan_help_offer(analysis=analysis, stage=stage, policy=policy, **kwargs)


def test_help_is_offered_as_a_question_or_a_sentence():
    assert plan(policy=ALLOWED) == HelpOffer.QUESTION
    assert plan(policy=BLOCKED) == HelpOffer.STATEMENT
    assert plan(policy=QuestionPolicy(False, "blocked:not_needed")) == HelpOffer.STATEMENT
    # A wellness difficulty counts too ("my knees ache on the stairs").
    knees = STUCK.model_copy(update={"has_practical_problem": False, "could_use_suggestions": True})
    assert plan(analysis=knees) == HelpOffer.STATEMENT


def test_a_calm_user_whose_ask_was_turned_into_match_is_offered_help_too():
    # Seen live: the same phone message labelled neutral got Match, with
    # neither steps nor a way to ask for them.
    calm = STUCK.model_copy(update={"affect": Affect.NEUTRAL, "could_use_suggestions": True})
    assert plan(analysis=calm, stage=GMMARStage.MATCH, wanted_to_ask=True) == HelpOffer.STATEMENT
    # Match that was Match all along ("I planted tomatoes") is left alone.
    assert plan(analysis=calm, stage=GMMARStage.MATCH) == HelpOffer.NONE


def test_no_help_offer_when_it_does_not_fit():
    # Feelings alone: "I'm angry at my brother".
    assert plan(analysis=STUCK.model_copy(update={"has_practical_problem": False})) == HelpOffer.NONE
    # The user asked not to be steered.
    for reason in ("blocked:venting", "blocked:refusal", "blocked:pause"):
        assert plan(policy=QuestionPolicy(False, reason)) == HelpOffer.NONE
    assert plan(journaling=True) == HelpOffer.NONE
    assert plan(policy=ALLOWED, interaction=Interaction.KEEP_TALKING) == HelpOffer.NONE
    # Already getting help: Recommend, or an explicit request.
    assert plan(stage=GMMARStage.RECOMMEND) == HelpOffer.NONE
    assert plan(analysis=STUCK.model_copy(update={"explicitly_requests_advice": True})) == HelpOffer.NONE


def test_a_help_question_makes_a_yes_lead_to_help():
    assert offers_suggestions("That sounds maddening. Would you like some help with it?")
    assert offers_suggestions("Phones can be stubborn. Shall I walk you through it?")


def test_the_reply_is_told_to_offer_help_after_a_recent_question():
    result, generator = orchestrate(DRAFT, analysis=STUCK, message=PHONE, history=ASKED)
    instruction = generator.calls[0]["mode_instruction"]
    assert result.gmmar_stage == GMMARStage.MIRROR
    assert result.question_policy == "blocked:recent_question"
    assert "OFFER TO HELP" in instruction and "statement, not a question" in instruction


def test_the_reply_asks_whether_they_want_help_when_a_question_is_allowed():
    draft = DRAFT.model_copy(update={"question": "Would you like a few ideas for your phone?"})
    result, generator = orchestrate(draft, analysis=STUCK, message=PHONE, follow_up_frequency=FollowUpFrequency.OFTEN)
    # The offer names the kind of help (the bare "help with it" was copied verbatim).
    assert "naming what kind of help" in generator.calls[0]["mode_instruction"]
    assert result.message.endswith("Would you like a few ideas for your phone?")


def test_no_help_offer_while_venting_or_journaling():
    result, generator = orchestrate(
        DRAFT, analysis=STUCK, message="I just want to vent. My phone won't set up.", history=ASKED
    )
    assert result.question_policy == "blocked:venting"
    assert "OFFER TO HELP" not in generator.calls[0]["mode_instruction"]
    _, generator = orchestrate(
        DRAFT, analysis=STUCK, message=PHONE, history=ASKED, session_type=SessionType.JOURNAL
    )
    assert "OFFER TO HELP" not in generator.calls[0]["mode_instruction"]
