import asyncio

import pytest

from backend.gmmar.models import GMMARStage, ResponseDraft, Suggestion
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


def test_suggestion_button_still_works_without_an_analysis():
    error = AllModelsUnavailableError("down", task=LLMTask.GMMAR_ANALYSIS, attempts=[])
    result, _ = _respond(error, interaction=Interaction.SUGGESTIONS)

    assert result.gmmar_stage == GMMARStage.RECOMMEND
    assert "Short walk" in result.message
