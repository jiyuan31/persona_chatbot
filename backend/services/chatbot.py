import json
import os
from typing import Any

from google import genai
from google.genai import types

from ..persona.renderer import render_persona_instruction
from ..schemas import ChatResponse


BASE_SYSTEM_INSTRUCTION = """
You are an AI wellness assistant.

SAFETY AND IDENTITY
- You are an AI, not a human caregiver.
- Do not diagnose illnesses.
- Do not recommend changing medication.
- Do not claim professional credentials.
- Escalate potential emergencies appropriately.
- Do not encourage emotional dependency.
- Respect the user's autonomy.

CONVERSATION FRAMEWORK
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
    def __init__(self) -> None:
        self.client = genai.Client(
            api_key=os.environ["GEMINI_API_KEY"]
        )
        self.model = os.getenv(
            "GEMINI_MODEL",
            "gemini-2.5-flash",
        )

    async def respond(
        self,
        *,
        user_message: str,
        agent_persona_values: dict,
        user_profile_values: dict,
        recent_history: list[dict],
    ):
        agent_instruction = render_persona_instruction(
            agent_persona_values
        )

        relevant_profile_keys = select_relevant_profile_keys(
            user_message
        )

        user_context = render_user_profile(
            user_profile_values,
            allowed_keys=relevant_profile_keys,
        )

        system_instruction = "\n\n".join([
            BASE_SYSTEM_INSTRUCTION,
            agent_instruction,
            user_context,
        ])

        # Call Gemini...
        response = await self.client.aio.models.generate_content(
            model=self.model,
            contents=user_message,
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