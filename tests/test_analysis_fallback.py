import asyncio

import pytest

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
from backend.gmmar.state_repository import ConversationStateRepository
from backend.gmmar.initiative import Interaction
from backend.llm.models import LLMTask
from backend.llm.provider import InvalidModelOutputError
from backend.llm.router import AllModelsUnavailableError


class FailingAnalyzer:
    def __init__(self, error):
        self.error = error

    async def analyze(self, **_kwargs):
        raise self.error


class RecordingGenerator:
    def __init__(self):
        self.calls = []

    async def generate(self, **kwargs):
        self.calls.append(kwargs)
        if kwargs["stage"] == GMMARStage.RECOMMEND:
            return ResponseDraft(
                acknowledgment="Here are some ideas.",
                suggestions=[Suggestion(title="Short walk", explanation="A few minutes outside.")],
            )
        return ResponseDraft(
            acknowledgment="Thanks for asking.",
            main_response="Afternoon tiredness often follows a natural dip in alertness.",
        )


def _respond(error, *, early=False, interaction=None):
    generator = RecordingGenerator()
    orchestrator = GMMAROrchestrator(
        analyzer=FailingAnalyzer(error),
        generator=generator,
        state_repository=ConversationStateRepository(),
    )

    async def failed_analysis():
        raise error

    async def run():
        return await orchestrator.respond(
            user_id="user",
            conversation_id="conversation",
            user_message="Why am I tired in the afternoon?",
            persona_instruction="",
            recent_history=[{"role": "model", "text": "Hello."}],
            interaction=interaction,
            **({"early_analysis": failed_analysis()} if early else {}),
        )

    return asyncio.run(run()), generator


@pytest.mark.parametrize("early", [False, True])
@pytest.mark.parametrize(
    "error",
    [
        AllModelsUnavailableError("down", task=LLMTask.GMMAR_ANALYSIS, attempts=[]),
        InvalidModelOutputError("bad json"),
    ],
)
def test_reply_is_still_written_when_the_analysis_fails(error, early):
    result, generator = _respond(error, early=early)

    assert result.analysis_unavailable is True
    assert result.needs_escalation is False
    # Answers instead of asking permission first.
    assert result.gmmar_stage == GMMARStage.MATCH
    assert "natural dip" in result.message
    assert len(generator.calls) == 1


@pytest.mark.parametrize("works", [True, False], ids=["analysis works", "analysis fails"])
def test_a_tapped_mood_shapes_the_reply_whether_or_not_the_analysis_works(works):
    """A mood button ("I'm struggling.") replaces the analysis's guess, or
    the neutral default when the analysis failed (seen live)."""
    generator = RecordingGenerator()
    orchestrator = GMMAROrchestrator(
        analyzer=MisreadingAnalyzer()
        if works
        else FailingAnalyzer(AllModelsUnavailableError("down", task=LLMTask.GMMAR_ANALYSIS, attempts=[])),
        generator=generator,
        state_repository=ConversationStateRepository(),
    )

    async def run():
        return await orchestrator.respond(
            user_id="user",
            conversation_id="conversation",
            user_message="I’m struggling.",
            persona_instruction="",
            recent_history=[{"role": "model", "text": "How are you doing today?"}],
            chosen_affect=Affect.SAD,
        )

    result = asyncio.run(run())
    assert result.analysis.affect == Affect.SAD
    # A sad turn is met first: mirrored, not answered matter-of-factly.
    assert result.gmmar_stage == GMMARStage.MIRROR
    assert generator.calls[0]["analysis"].affect == Affect.SAD


class MisreadingAnalyzer:
    """Works, but reads "Why not" as a question, as the live model did."""

    async def analyze(self, **_kwargs):
        return TurnAnalysis(intent=UserIntent.INFORMATION_REQUEST, concise_reason="asks why")


def _after_an_offer(message, *, offered=True, analyzer=None):
    """The last reply offered ideas; the analysis then fails (or misreads)."""
    generator = RecordingGenerator()
    orchestrator = GMMAROrchestrator(
        analyzer=analyzer or FailingAnalyzer(AllModelsUnavailableError("down", task=LLMTask.GMMAR_ANALYSIS, attempts=[])),
        generator=generator,
        state_repository=ConversationStateRepository(),
    )

    async def run():
        await orchestrator.state_repository.save(
            user_id="user",
            conversation_id="conversation",
            state=ConversationState(greeted=True, awaiting_advice_permission=offered),
        )
        return await orchestrator.respond(
            user_id="user",
            conversation_id="conversation",
            user_message=message,
            persona_instruction="",
            recent_history=[{"role": "model", "text": "Would you like a few gentle ideas?"}],
        )

    return asyncio.run(run())


@pytest.mark.parametrize("message", ["Yes please", "Why not?", "Sure."])
def test_a_plain_yes_to_an_offer_gets_the_ideas_without_an_analysis(message):
    result = _after_an_offer(message)

    assert result.analysis_unavailable is True
    assert result.gmmar_stage == GMMARStage.RECOMMEND
    assert "Short walk" in result.message


@pytest.mark.parametrize("message", ["Why not", "Yes please", "Sure."])
def test_a_plain_yes_to_an_offer_gets_the_ideas_even_when_the_analysis_misreads_it(message):
    # Seen live: "Why not" got "That is a fair question..." and no ideas.
    result = _after_an_offer(message, analyzer=MisreadingAnalyzer())

    assert result.analysis_unavailable is False
    assert result.gmmar_stage == GMMARStage.RECOMMEND
    assert "Short walk" in result.message


def test_a_yes_with_no_offer_pending_is_still_just_answered():
    assert _after_an_offer("Yes", offered=False).gmmar_stage == GMMARStage.MATCH


def test_more_than_a_yes_is_still_just_answered_without_an_analysis():
    assert _after_an_offer("Yes. My knees hurt in the morning.").gmmar_stage == GMMARStage.MATCH


def test_suggestion_button_still_works_without_an_analysis():
    error = AllModelsUnavailableError("down", task=LLMTask.GMMAR_ANALYSIS, attempts=[])
    result, _ = _respond(error, interaction=Interaction.SUGGESTIONS)

    assert result.gmmar_stage == GMMARStage.RECOMMEND
    assert "Short walk" in result.message
