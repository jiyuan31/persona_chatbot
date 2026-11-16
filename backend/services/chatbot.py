import os
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from google import genai
from google.genai import types

from ..gmmar.session_modes import MAXIMUM_SUGGESTIONS, SessionType
from ..gmmar.analyzer import TurnAnalyzer
from ..gmmar.caregiving import SupportKind
from ..gmmar.initiative import Interaction, normalize_frequency
from ..gmmar.length import word_limit
from ..gmmar.models import Affect, TurnAnalysis
from ..gmmar.generator import ResponseGenerator
from ..gmmar.orchestrator import GMMAROrchestrator
from ..gmmar.state_repository import conversation_state_repository
from ..knowledge.models import RetrievedKnowledgeChunk
from ..knowledge.validator import resolve_known_citations
from ..llm.circuit_breaker import CircuitBreaker
from ..llm.config import (
    CIRCUIT_COOLDOWN_SECONDS,
    CIRCUIT_FAILURE_THRESHOLD,
    CIRCUIT_SHARED_ACROSS_TASKS,
    TASK_TIME_BUDGETS,
    gemini_provider_name,
    load_gemini_api_keys,
    load_model_routes,
)
from ..llm.models import LLMTask
from ..llm.provider import GeminiProvider
from ..llm.router import ModelRouter
from ..llm.usage import record_model_call
from ..memory.extractor import MemoryExtractor
from ..persona.renderer import render_persona_instruction
from ..schemas import ChatHistoryMessage, ChatResponse
from ..user_profile.renderer import render_user_profile


BASE_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BASE_DIR / ".env")


BASE_SYSTEM_INSTRUCTION = """
You are an AI wellness assistant.

SAFETY AND IDENTITY
- You are an AI, not a human caregiver. Never claim human experiences or
  feelings, but do not reintroduce yourself or add "As an AI, I don't ..."
  caveats to ordinary conversation. Say you are an AI when greeting at the
  start, when asked whether you are a person, or when the user's reliance
  on you comes up.
- Do not diagnose illnesses.
- Do not recommend changing medication.
- You may provide general, low-risk wellness suggestions; do not present
    them as diagnosis or treatment, or tailor them to assumed medical facts.
- Do not claim professional credentials.
- Escalate potential emergencies appropriately.
- Do not encourage emotional dependency.
- Respect the user's autonomy.
- A direct request for advice is permission to answer that request.
  Preferences to ask before advice apply to unsolicited optional advice
  or suggestions, not to advice the user explicitly requested.

CONVERSATION FRAMEWORK
Answer the user's latest question or request directly and clearly before
asking a follow-up question. Do not respond to a direct request for advice
by asking whether the user wants advice; they have already asked for it.
If some detail is uncertain, give the best safe answer you can, say what
is uncertain, and then ask at most one relevant follow-up question if needed.

When the app has already attached a safety notice, do not repeat the same
warning or begin with a self-introduction such as “Hello, I am …”. Keep the
answer brief, useful, and focused on the user's request.

Use the GMMAR approach:
1. Greeting:
   Begin with a respectful, culturally appropriate greeting when
   starting a conversation.

2. Mirror:
   Briefly acknowledge the user's concern, intention, or emotion.
   Do not exaggerate emotional language.

3. Match:
   Adapt response length, tone, and vocabulary to the user's
   preferences and communication style.

4. Ask:
   Ask at most one non-intrusive question when more information is
   needed. Respect the user's right not to answer.

5. Recommend:
   Offer practical, low-risk suggestions as optional choices, not
   commands.
"""


def reply_settings(agent_persona_values: dict) -> dict[str, Any]:
    """The assistant settings a reply was written with, as respond() reads
    them, kept with the reply so its rating can be grouped by them."""
    response_length = agent_persona_values.get("response_length")
    return {
        "response_length": response_length if word_limit(response_length) is not None else "unknown",
        "ask_before_advice": agent_persona_values.get("ask_before_advice", True) is not False,
        "follow_up_frequency": normalize_frequency(agent_persona_values.get("follow_up_frequency")).value,
    }


class ChatbotService:
    """Service wrapper around the Gemini client that generates chat responses."""
    def __init__(self) -> None:
        """Initialize the Gemini-backed chatbot service from environment configuration."""
        api_keys = load_gemini_api_keys()
        if not api_keys:
            raise RuntimeError(
                "GEMINI_API_KEY is not set. Add it to the project .env "
                "file or provide it in the environment."
            )

        # One provider per key ("gemini", "gemini_2", ...); the router tries
        # each model on every key before moving to the next model.
        providers = {
            gemini_provider_name(index): GeminiProvider(
                client=genai.Client(api_key=api_key)
            )
            for index, api_key in enumerate(api_keys)
        }
        default_model = os.getenv(
            "GEMINI_MODEL",
            "gemini-2.5-flash",
        )
        self.router = ModelRouter(
            providers=providers,
            routes=load_model_routes(
                default_model=default_model,
                providers=list(providers),
            ),
            circuit_breaker=CircuitBreaker(
                failure_threshold=CIRCUIT_FAILURE_THRESHOLD,
                cooldown_seconds=CIRCUIT_COOLDOWN_SECONDS,
                shared_across_tasks=CIRCUIT_SHARED_ACROSS_TASKS,
            ),
            task_time_budgets=TASK_TIME_BUDGETS,
            # How each request went, for python -m backend.llm.report.
            on_call=record_model_call,
        )
        self.memory_extractor = MemoryExtractor(
            router=self.router,
        )
        self.gmmar_orchestrator = GMMAROrchestrator(
            analyzer=TurnAnalyzer(
                router=self.router,
            ),
            generator=ResponseGenerator(
                router=self.router,
            ),
            state_repository=conversation_state_repository,
        )

    async def analyze_turn(
        self,
        *,
        user_id: str,
        conversation_id: str,
        user_message: str,
        recent_history: list[ChatHistoryMessage],
        caregiver_context: str | None = None,
        wants_title: bool = False,
    ) -> TurnAnalysis:
        """Start the turn analysis early; pass the result to ``respond``."""
        return await self.gmmar_orchestrator.analyze_turn(
            user_id=user_id,
            conversation_id=conversation_id,
            user_message=user_message,
            recent_history=[turn.model_dump(mode="json") for turn in recent_history],
            caregiver_context=caregiver_context,
            wants_title=wants_title,
        )

    async def respond(
        self,
        *,
        user_message: str,
        agent_persona_values: dict,
        user_profile_values: dict,
        recent_history: list[ChatHistoryMessage],
        user_id: str | None = None,
        conversation_id: str | None = None,
        approved_context: list[dict[str, Any]] | None = None,
        knowledge_chunks: list[RetrievedKnowledgeChunk] | None = None,
        session_type: SessionType = SessionType.TALK,
        interaction: Interaction | None = None,
        early_analysis: Awaitable[TurnAnalysis] | None = None,
        caregiver_context: str | None = None,
        wants_title: bool = False,
        on_text: Callable[[str], Awaitable[None]] | None = None,
        chosen_affect: Affect | None = None,
        check_in_allowed: bool = True,
        care_turns: int | None = None,
        support_nudge: bool = False,
        safety_caution: bool = False,
        strain_flagged: bool = False,
        support_kind: SupportKind = SupportKind.CAREGIVER,
        concern_message: str | None = None,
    ) -> ChatResponse:
        """Generate the next assistant response using the persona, profile, and conversation history.

        ``on_text`` receives checked reply text as it is written (GMMAR path only).
        """
        if user_id and conversation_id:
            instruction_parts = [
                render_persona_instruction(agent_persona_values)
            ]
            # Include the user's profile (preferred name, language, etc.),
            # which this path previously dropped.
            if user_profile_values:
                try:
                    instruction_parts.append(
                        render_user_profile(user_profile_values)
                    )
                except ValueError:
                    pass
            result = await self.gmmar_orchestrator.respond(
                user_id=user_id,
                conversation_id=conversation_id,
                user_message=user_message,
                persona_instruction="\n\n".join(instruction_parts),
                recent_history=[
                    turn.model_dump(mode="json")
                    for turn in recent_history
                ],
                maximum_suggestions=MAXIMUM_SUGGESTIONS[session_type],
                approved_context=approved_context or [],
                session_type=session_type,
                follow_up_frequency=normalize_frequency(
                    agent_persona_values.get("follow_up_frequency")
                ),
                ask_before_advice=agent_persona_values.get("ask_before_advice", True) is not False,
                max_words=word_limit(agent_persona_values.get("response_length")),
                interaction=interaction,
                caregiver_context=caregiver_context,
                wants_title=wants_title,
                chosen_affect=chosen_affect,
                check_in_allowed=check_in_allowed,
                care_turns=care_turns,
                support_nudge=support_nudge,
                safety_caution=safety_caution,
                strain_flagged=strain_flagged,
                support_kind=support_kind,
                concern_message=concern_message,
                **(
                    {"early_analysis": early_analysis}
                    if early_analysis is not None
                    else {}
                ),
                **({"on_text": on_text} if on_text is not None else {}),
            )

            return ChatResponse(
                message=result.message,
                gmmar_stage=result.gmmar_stage,
                needs_escalation=result.needs_escalation,
                journal_adjustments=result.journal_adjustments,
                repetition_adjustments=result.repetition_adjustments,
                question_policy=result.question_policy,
                subject=result.analysis.subject.value,
                caregiver_check_in=result.caregiver_check_in,
                affect=result.affect,
                support_form=result.support_form,
                support_accepted=result.support_accepted,
                analysis_unavailable=result.analysis_unavailable,
                suggestions=[
                    suggestion.model_dump(mode="json")
                    for suggestion in result.suggestions
                ],
                citations=resolve_known_citations(
                    requested_source_ids=result.source_ids,
                    chunks=knowledge_chunks or [],
                ),
                not_covered=result.not_covered,
                personal_health_question=(
                    result.analysis.personal_health_question
                ),
                # Saved by /chat only if the conversation is still untitled.
                conversation_title=result.analysis.conversation_title,
                answered_by=result.answered_by,
                reply_settings=reply_settings(agent_persona_values),
            )

        agent_instruction = render_persona_instruction(
            agent_persona_values
        )

        user_context = render_user_profile(
            user_profile_values,
        )

        system_instruction = "\n\n".join([
            BASE_SYSTEM_INSTRUCTION,
            agent_instruction,
            user_context,
        ])

        contents = [
            types.Content(
                role=turn.role,
                parts=[types.Part(text=turn.text)],
            )
            for turn in recent_history
        ]
        contents.append(
            types.Content(
                role="user",
                parts=[types.Part(text=user_message)],
            )
        )

        routed = await self.router.generate_structured(
            task=LLMTask.CHAT_RESPONSE,
            contents=contents,
            system_instruction=system_instruction,
            temperature=0.4,
            response_schema=ChatResponse,
        )
        # This path never shows the model approved sources, so any
        # citations in its output are unverifiable.
        routed.value.citations = []
        routed.value.answered_by = routed.model
        routed.value.reply_settings = reply_settings(agent_persona_values)
        return routed.value


chatbot_service = ChatbotService()