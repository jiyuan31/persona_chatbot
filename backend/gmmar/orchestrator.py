from typing import Any

from .analyzer import TurnAnalyzer
from .generator import ResponseGenerator
from .models import GMMARResult, GMMARStage
from .policy import select_gmmar_stage, update_conversation_state
from .state_repository import ConversationStateRepository
from .validator import (
    InvalidGMMARResponse,
    compose_message,
    create_fallback_draft,
    normalize_draft,
)


class GMMAROrchestrator:
    """Coordinates analysis, stage selection, drafting, and state updates for one chat turn."""
    def __init__(
        self,
        *,
        analyzer: TurnAnalyzer,
        generator: ResponseGenerator,
        state_repository: ConversationStateRepository,
    ) -> None:
        """Store the analyzer, generator, and state repository used by the orchestrator."""
        self.analyzer = analyzer
        self.generator = generator
        self.state_repository = state_repository

    async def respond(
        self,
        *,
        user_id: str,
        conversation_id: str,
        user_message: str,
        persona_instruction: str,
        recent_history: list[dict[str, Any]],
        maximum_suggestions: int = 3,
        approved_context: list[dict[str, Any]] | None = None,
    ) -> GMMARResult:
        """Handle one user turn end-to-end: analyze, draft, validate, and persist conversational state."""
        state = await self.state_repository.get(
            user_id=user_id,
            conversation_id=conversation_id,
        )

        analysis = await self.analyzer.analyze(
            user_message=user_message,
            state=state,
            recent_history=recent_history,
        )

        if analysis.possible_safety_concern:
            return GMMARResult(
                message=(
                    "This may need prompt attention from a "
                    "qualified healthcare professional. "
                    "If you may be in immediate danger, contact "
                    "your local emergency service or someone "
                    "you trust nearby."
                ),
                gmmar_stage=GMMARStage.ASK,
                analysis=analysis,
                needs_escalation=True,
                suggestions=[],
            )

        stage = select_gmmar_stage(
            analysis=analysis,
            state=state,
        )

        draft = await self.generator.generate(
            user_message=user_message,
            stage=stage,
            analysis=analysis,
            state=state,
            persona_instruction=persona_instruction,
            recent_history=recent_history,
            approved_context=approved_context,
            maximum_suggestions=maximum_suggestions,
        )

        try:
            normalized = normalize_draft(
                stage=stage,
                draft=draft,
                maximum_suggestions=maximum_suggestions,
            )
        except InvalidGMMARResponse:
            normalized = create_fallback_draft(stage)

        message = compose_message(
            stage=stage,
            draft=normalized,
        )

        new_state = update_conversation_state(
            previous=state,
            selected_stage=stage,
            analysis=analysis,
        )

        await self.state_repository.save(
            user_id=user_id,
            conversation_id=conversation_id,
            state=new_state,
        )

        return GMMARResult(
            message=message,
            gmmar_stage=stage,
            analysis=analysis,
            needs_escalation=False,
            suggestions=normalized.suggestions,
        )
