import json
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from google import genai
from google.genai import types

from ..gmmar.analyzer import TurnAnalyzer
from ..gmmar.generator import ResponseGenerator
from ..gmmar.models import GMMARStage
from ..gmmar.orchestrator import GMMAROrchestrator
from ..gmmar.state_repository import conversation_state_repository
from ..memory.extractor import MemoryExtractor
from ..persona.renderer import render_persona_instruction
from ..schemas import ChatHistoryMessage, ChatResponse
from ..user_profile.renderer import render_user_profile


BASE_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BASE_DIR / ".env")


BASE_SYSTEM_INSTRUCTION = """
You are an AI wellness assistant.

SAFETY AND IDENTITY
- You are an AI, not a human caregiver.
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


class ChatbotService:
    """Service wrapper around the Gemini client that generates chat responses."""
    def __init__(self) -> None:
        """Initialize the Gemini-backed chatbot service from environment configuration."""
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise RuntimeError(
                "GEMINI_API_KEY is not set. Add it to the project .env "
                "file or provide it in the environment."
            )

        self.client = genai.Client(
            api_key=api_key
        )
        self.model = os.getenv(
            "GEMINI_MODEL",
            "gemini-2.5-flash",
        )
        self.memory_extractor = MemoryExtractor(
            client=self.client,
            model=self.model,
        )
        self.gmmar_orchestrator = GMMAROrchestrator(
            analyzer=TurnAnalyzer(
                client=self.client,
                model=self.model,
            ),
            generator=ResponseGenerator(
                client=self.client,
                model=self.model,
            ),
            state_repository=conversation_state_repository,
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
    ) -> ChatResponse:
        """Generate the next assistant response using the persona, profile, and conversation history."""
        if user_id and conversation_id:
            result = await self.gmmar_orchestrator.respond(
                user_id=user_id,
                conversation_id=conversation_id,
                user_message=user_message,
                persona_instruction=render_persona_instruction(
                    agent_persona_values
                ),
                recent_history=[
                    turn.model_dump(mode="json")
                    for turn in recent_history
                ],
                maximum_suggestions=3,
                approved_context=approved_context or [],
            )

            return ChatResponse(
                message=result.message,
                gmmar_stage=result.gmmar_stage,
                needs_escalation=result.needs_escalation,
                suggestions=[
                    suggestion.model_dump(mode="json")
                    for suggestion in result.suggestions
                ],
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

        response = await self.client.aio.models.generate_content(
            model=self.model,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                temperature=0.4,
                response_mime_type="application/json",
                response_schema=ChatResponse,
            ),
        )

        if getattr(response, "parsed", None) is not None:
            return ChatResponse.model_validate(
                response.parsed
            )

        if not response.text:
            raise RuntimeError(
                "Gemini returned an empty response."
            )

        return ChatResponse.model_validate_json(
            response.text
        )


chatbot_service = ChatbotService()