"""Gemini-backed chat service used by the persona assistant API."""

import json
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from google import genai
from google.genai import types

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
- Do not claim professional credentials.
- Escalate potential emergencies appropriately.
- Do not encourage emotional dependency.
- Respect the user's autonomy.
- Preferences to ask before advice apply only to optional advice or
  suggestions, never to answering a direct question.

CONVERSATION FRAMEWORK
First answer the user's current question directly and clearly.
Do not replace an answer with a follow-up question. If some detail is
uncertain, give the best safe answer you can, say what is uncertain,
and then ask at most one relevant follow-up question if needed.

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

    async def respond(
        self,
        *,
        user_message: str,
        agent_persona_values: dict,
        user_profile_values: dict,
        recent_history: list[ChatHistoryMessage],
    ) -> ChatResponse:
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