import json
import os
import random
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, model_validator

from ...core.base import GamePlugin
from ...core.models import GameAction, GameDefinition, GameView


MEDIA_BASE_URL = os.getenv(
    "MEDIA_BASE_URL",
    "http://localhost:8000/media",
).rstrip("/")
ICON_URL = f"{MEDIA_BASE_URL}/games/memory-lane/icon.svg"

CONTENT_PATH = Path(__file__).with_name("content.json")
PROMPTS = json.loads(CONTENT_PATH.read_text(encoding="utf-8"))
PROMPTS_BY_ID = {prompt["id"]: prompt for prompt in PROMPTS}
DEFAULT_TOPIC_COUNT = 3

# Neutral on purpose: someone may share a sad memory, so never "How lovely!".
ACKNOWLEDGEMENTS = (
    "Thank you for sharing that.",
    "Thank you for telling me about that.",
    "I appreciate you sharing that memory.",
)


class MemoryLaneState(BaseModel):
    """Progress only. What the person writes is never stored here."""

    prompt_ids: list[str] = Field(min_length=1)
    current_index: int = Field(default=0, ge=0)
    stage: Literal["prompt", "follow_up"] = "prompt"
    answers_shared: int = Field(default=0, ge=0)
    feedback: str | None = None
    finished: bool = False
    cancelled: bool = False

    @model_validator(mode="after")
    def validate_prompts(self):
        if any(prompt_id not in PROMPTS_BY_ID for prompt_id in self.prompt_ids):
            raise ValueError("The game references an unknown prompt.")
        if self.current_index > len(self.prompt_ids):
            raise ValueError("The game position is invalid.")
        return self


class MemoryLaneGame(GamePlugin):
    @property
    def definition(self) -> GameDefinition:
        return GameDefinition(
            id="memory_lane",
            version=1,
            title="Memory Lane",
            description="Gentle questions about good memories, to share at your own pace.",
            instructions=(
                "Answer in your own words, as much or as little as you like. "
                "Skip any question you would rather not answer. There are no "
                "right or wrong answers, and your answers are not saved."
            ),
            estimated_minutes=8,
            supports=["reminiscence", "conversation", "wellbeing"],
            icon_url=ICON_URL,
            uses_gemini=False,
            requires_images=False,
        )

    async def create_initial_state(
        self,
        *,
        user_id: str,
        preferences: dict[str, Any],
    ) -> dict[str, Any]:
        topic_count = preferences.get("topic_count", DEFAULT_TOPIC_COUNT)
        if (
            not isinstance(topic_count, int)
            or isinstance(topic_count, bool)
            or not 1 <= topic_count <= len(PROMPTS)
        ):
            raise ValueError(f"topic_count must be between 1 and {len(PROMPTS)}.")
        return MemoryLaneState(
            prompt_ids=random.sample(list(PROMPTS_BY_ID), k=topic_count),
        ).model_dump()

    async def validate_state(self, state: dict[str, Any]) -> dict[str, Any]:
        try:
            return MemoryLaneState.model_validate(state).model_dump()
        except ValidationError as exc:
            raise ValueError("The saved Memory Lane session is invalid.") from exc

    async def render(
        self,
        *,
        state: dict[str, Any],
        user_context: dict[str, Any],
    ) -> GameView:
        current = MemoryLaneState.model_validate(state)
        total = len(current.prompt_ids)

        if current.finished:
            if current.cancelled:
                message = "We stopped here. You can visit Memory Lane again any time."
            elif current.answers_shared:
                message = (
                    "Thank you for sharing these memories with me. "
                    "You can visit Memory Lane again any time."
                )
            else:
                message = "That is perfectly fine. You can visit Memory Lane again any time."
            return GameView(
                type="summary",
                title="Memory Lane",
                message=message,
                can_skip=False,
                can_pause=False,
                can_end=False,
                progress_text="Finished",
            )

        prompt = PROMPTS_BY_ID[current.prompt_ids[current.current_index]]
        question = prompt["follow_up"] if current.stage == "follow_up" else prompt["prompt"]
        message = f"{current.feedback}\n\n{question}" if current.feedback else question
        return GameView(
            type="text_input",
            title="Memory Lane",
            message=message,
            allow_text_input=True,
            input_multiline=True,
            input_placeholder="Type as much or as little as you like",
            progress_text=f"Memory {current.current_index + 1} of {total}",
        )

    async def handle_action(
        self,
        *,
        state: dict[str, Any],
        action: GameAction,
        user_context: dict[str, Any],
    ) -> dict[str, Any]:
        current = MemoryLaneState.model_validate(state)
        if current.finished:
            raise ValueError("This Memory Lane session is already finished.")

        if action.type == "end":
            current.finished = True
            current.cancelled = True
            current.feedback = None
            return current.model_dump()
        if action.type in {"pause", "resume", "start"}:
            return current.model_dump()
        if action.type == "skip":
            self._next_topic(current)
            current.feedback = None if current.finished else "That is fine. Here is a different one."
            return current.model_dump()
        if action.type != "submit_text":
            raise ValueError("That action is not supported by Memory Lane.")

        # The text itself is not kept: only that something was shared.
        current.answers_shared += 1
        acknowledgement = ACKNOWLEDGEMENTS[current.answers_shared % len(ACKNOWLEDGEMENTS)]
        if current.stage == "prompt":
            current.stage = "follow_up"
            current.feedback = acknowledgement
            return current.model_dump()
        current.feedback = acknowledgement
        return self._next_topic(current).model_dump()

    @staticmethod
    def _next_topic(state: MemoryLaneState) -> MemoryLaneState:
        state.current_index += 1
        state.stage = "prompt"
        if state.current_index >= len(state.prompt_ids):
            state.finished = True
        return state
