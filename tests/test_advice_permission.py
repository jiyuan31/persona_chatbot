"""Ask before ordinary advice: when it is asked, and what a "yes" does next."""
import asyncio

import pytest

from backend.gmmar.initiative import is_plain_yes, offers_suggestions
from backend.gmmar.models import (
    Affect,
    ConversationState,
    GMMARStage,
    ResponseDraft,
    Suggestion,
    TurnAnalysis,
    UserIntent,
)
from backend.gmmar.orchestrator import GMMAROrchestrator
from backend.gmmar.policy import select_gmmar_stage
from backend.gmmar.state_repository import ConversationStateRepository

GREETED = ConversationState(greeted=True)


def difficulty(**updates):
    """ "My knees have been stiff in the mornings." """
    values = {"intent": UserIntent.EMOTIONAL_DISCLOSURE, "affect": Affect.TIRED, "could_use_suggestions": True}
    return TurnAnalysis(concise_reason="test", **(values | updates))


def test_difficulty_without_a_request_asks_permission_first():
    assert select_gmmar_stage(analysis=difficulty(), state=GREETED) == GMMARStage.ASK


def test_difficulty_also_asks_when_read_as_an_answer():
    # After "What's on your mind?" the analyzer often calls it an answer.
    analysis = difficulty(intent=UserIntent.ANSWER_TO_QUESTION, affect=Affect.NEUTRAL)
    assert select_gmmar_stage(analysis=analysis, state=GREETED) == GMMARStage.ASK


def test_suggestions_okay_setting_recommends_directly():
    stage = select_gmmar_stage(analysis=difficulty(), state=GREETED, ask_before_advice=False)
    assert stage == GMMARStage.RECOMMEND


def test_permission_already_granted_recommends():
    state = ConversationState(greeted=True, advice_permission_granted=True)
    assert select_gmmar_stage(analysis=difficulty(), state=state) == GMMARStage.RECOMMEND


@pytest.mark.parametrize("affect", [Affect.SAD, Affect.WORRIED, Affect.FRUSTRATED, Affect.ANGRY])
def test_distress_is_met_before_any_offer(affect):
    assert select_gmmar_stage(analysis=difficulty(affect=affect), state=GREETED) == GMMARStage.MIRROR


def test_grief_alone_is_mirrored():
    analysis = TurnAnalysis(intent=UserIntent.EMOTIONAL_DISCLOSURE, affect=Affect.SAD, concise_reason="test")
    assert select_gmmar_stage(analysis=analysis, state=GREETED) == GMMARStage.MIRROR


def test_small_talk_is_matched_not_asked():
    analysis = TurnAnalysis(intent=UserIntent.OTHER, concise_reason="test")
    assert select_gmmar_stage(analysis=analysis, state=GREETED) == GMMARStage.MATCH


def test_explicit_request_still_recommends():
    analysis = difficulty(intent=UserIntent.ADVICE_REQUEST, affect=Affect.NEUTRAL, explicitly_requests_advice=True)
    assert select_gmmar_stage(analysis=analysis, state=GREETED) == GMMARStage.RECOMMEND


@pytest.mark.parametrize("affect", [Affect.TIRED, Affect.WORRIED, Affect.SAD, Affect.FRUSTRATED])
def test_request_for_advice_is_answered_in_any_tone(affect):
    # "I'm exhausted, what can I do to sleep better?"
    analysis = TurnAnalysis(
        intent=UserIntent.ADVICE_REQUEST,
        affect=affect,
        explicitly_requests_advice=True,
        concise_reason="test",
    )
    assert select_gmmar_stage(analysis=analysis, state=GREETED) == GMMARStage.RECOMMEND


def test_unclear_request_in_a_worried_tone_gets_no_suggestions_yet():
    analysis = TurnAnalysis(
        intent=UserIntent.ADVICE_REQUEST,
        affect=Affect.WORRIED,
        explicitly_requests_advice=True,
        needs_clarification=True,
        has_enough_information=False,
        concise_reason="test",
    )
    # Mirror the worry (one question allowed) rather than guess at advice.
    assert select_gmmar_stage(analysis=analysis, state=GREETED) == GMMARStage.MIRROR


def test_tired_yes_after_an_offer_recommends():
    state = ConversationState(greeted=True, awaiting_advice_permission=True)
    analysis = TurnAnalysis(
        intent=UserIntent.ACCEPTANCE, affect=Affect.TIRED, accepts_previous_advice=True, concise_reason="test"
    )
    assert select_gmmar_stage(analysis=analysis, state=state) == GMMARStage.RECOMMEND


def test_refusal_still_wins_over_a_request():
    analysis = TurnAnalysis(
        intent=UserIntent.REFUSAL,
        affect=Affect.TIRED,
        explicitly_requests_advice=True,
        rejects_previous_advice=True,
        concise_reason="test",
    )
    assert select_gmmar_stage(analysis=analysis, state=GREETED) == GMMARStage.MIRROR


def test_yes_after_an_offer_recommends():
    state = ConversationState(greeted=True, awaiting_advice_permission=True)
    analysis = TurnAnalysis(intent=UserIntent.ACCEPTANCE, accepts_previous_advice=True, concise_reason="test")
    assert select_gmmar_stage(analysis=analysis, state=state) == GMMARStage.RECOMMEND


@pytest.mark.parametrize(
    "reply",
    [
        "That sounds tiring.\n\nWould you like a few gentle ideas to ease the stiffness?",
        "Mornings can be slow. Would you like to explore some ways to loosen up?",
        "Shall I share some tips?",
        "Would it help to hear a few things you could try?",
        # Offers of something concrete, missed before (a "yes" then got no ideas).
        "Would you like to explore some gentle bedtime routines that do not involve medication?",
        "Would you like to hear about a couple of gentle stretches?",
        "Would you like me to share those gentle stretches?",
        "Would you like to hear about a different meal option?",
        "Would you like to explore a beginner-friendly recipe for a simple stir-fry today?",
    ],
)
def test_offers_are_recognised(reply):
    assert offers_suggestions(reply)


@pytest.mark.parametrize(
    "reply",
    [
        "Would you like to tell me more about it?",
        "What kind of tomatoes did you plant?",
        "Here are some ideas that might help.",
        "Would you like some ideas? Or would you rather just talk?",
        "Would you like to talk about what might be keeping you awake?",
        "Would you like to discuss outdoor or indoor walking preferences?",
        "What kind of games do you usually enjoy playing?",
    ],
)
def test_other_questions_are_not_offers(reply):
    assert not offers_suggestions(reply)


@pytest.mark.parametrize("message", ["Yes", "Yes please.", "Why not?", "Sure!", "OK, thanks", "I’d like that"])
def test_plain_yes(message):
    assert is_plain_yes(message)


@pytest.mark.parametrize("message", ["No", "Not really", "Yes. My knees hurt.", "Yes, my mother would like that"])
def test_more_than_a_plain_yes(message):
    assert not is_plain_yes(message)


class SequenceAnalyzer:
    def __init__(self, analyses):
        self.analyses = list(analyses)

    async def analyze(self, **_kwargs):
        return self.analyses.pop(0)


class StageDrafts:
    def __init__(self):
        self.stages = []

    async def generate(self, *, stage, **_kwargs):
        self.stages.append(stage)
        if stage == GMMARStage.RECOMMEND:
            return ResponseDraft(
                acknowledgment="Here are two ideas.",
                suggestions=[
                    Suggestion(title="Ankle pumps", explanation="Point and flex your feet before getting up."),
                    Suggestion(title="Warm shower", explanation="Warmth can loosen stiff joints."),
                ],
            )
        return ResponseDraft(
            acknowledgment="Stiff mornings can slow the whole day down.",
            question="Would you like a few gentle ideas to ease it?",
        )


def _conversation(first_analysis):
    generator = StageDrafts()
    orchestrator = GMMAROrchestrator(
        analyzer=SequenceAnalyzer(
            [
                first_analysis,
                TurnAnalysis(intent=UserIntent.ACCEPTANCE, accepts_previous_advice=True, concise_reason="yes"),
            ]
        ),
        generator=generator,
        state_repository=ConversationStateRepository(),
    )
    history = [{"role": "model", "text": "Hello. What's on your mind today?"}]

    async def run():
        await orchestrator.state_repository.save(user_id="u", conversation_id="c", state=GREETED)
        results = []
        for message in ["My knees have been stiff in the mornings.", "Yes please."]:
            result = await orchestrator.respond(
                user_id="u",
                conversation_id="c",
                user_message=message,
                persona_instruction="",
                recent_history=history,
            )
            results.append(result)
            history.extend([{"role": "user", "text": message}, {"role": "model", "text": result.message}])
        return results

    return asyncio.run(run()), generator


def test_asking_first_then_yes_gives_suggestions():
    (first, second), generator = _conversation(difficulty())

    assert generator.stages == [GMMARStage.ASK, GMMARStage.RECOMMEND]
    assert first.message.endswith("Would you like a few gentle ideas to ease it?")
    assert "Ankle pumps" in second.message


def test_an_offer_from_another_stage_also_counts():
    # Read as plain news: Match. The reply still ends with an offer, so the
    # "yes" that follows is an acceptance of it.
    (_, second), generator = _conversation(
        TurnAnalysis(intent=UserIntent.ANSWER_TO_QUESTION, concise_reason="news")
    )

    assert generator.stages == [GMMARStage.MATCH, GMMARStage.RECOMMEND]
    assert second.gmmar_stage == GMMARStage.RECOMMEND
