from collections.abc import Sequence
import json
import os
import random
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, model_validator

from ...core.base import GamePlugin
from ...core.variety import pick_fresh, reached
from ...core.models import GameAction, GameDefinition, GameLevel, GameOption, GameView


MEDIA_BASE_URL = os.getenv(
    "MEDIA_BASE_URL",
    "http://localhost:8000/media",
).rstrip("/")
ICON_URL = f"{MEDIA_BASE_URL}/games/memory-lane/icon.svg"
PICTURE_BASE_URL = f"{MEDIA_BASE_URL}/games/memory-lane/pictures"

CONTENT_PATH = Path(__file__).with_name("content.json")
PROMPTS = json.loads(CONTENT_PATH.read_text(encoding="utf-8"))
PROMPTS_BY_ID = {prompt["id"]: prompt for prompt in PROMPTS}
DEFAULT_TOPIC_COUNT = 3

# "With pictures": an everyday thing from the past, a question about it and a
# few more to ask, for a caregiver and the person they care for to look at
# together. A picture can bring back a memory a question in words cannot, and
# nothing is typed: the talking happens out loud.
PICTURES = json.loads(Path(__file__).with_name("pictures.json").read_text(encoding="utf-8"))
PICTURES_BY_ID = {picture["id"]: picture for picture in PICTURES}
DEFAULT_PICTURE_COUNT = 6
NEXT_OPTION = "next"
MODES = ("words", "pictures")

# Neutral on purpose: someone may share a sad memory, so never "How lovely!".
ACKNOWLEDGEMENTS = (
    "Thank you for sharing that.",
    "Thank you for telling me about that.",
    "I appreciate you sharing that memory.",
)


class MemoryLaneState(BaseModel):
    """Progress only. What the person writes is never stored here."""

    # Games saved before the picture mode have no mode: they are in words.
    mode: Literal["words", "pictures"] = "words"
    # Prompt ids in words; picture ids with pictures.
    prompt_ids: list[str] = Field(min_length=1)
    current_index: int = Field(default=0, ge=0)
    stage: Literal["prompt", "follow_up"] = "prompt"
    answers_shared: int = Field(default=0, ge=0)
    feedback: str | None = None
    finished: bool = False
    cancelled: bool = False

    @model_validator(mode="after")
    def validate_prompts(self):
        known = PICTURES_BY_ID if self.mode == "pictures" else PROMPTS_BY_ID
        if any(prompt_id not in known for prompt_id in self.prompt_ids):
            raise ValueError("The game references an unknown prompt.")
        if self.mode == "pictures" and self.stage != "prompt":
            raise ValueError("Pictures have no follow-up stage.")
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
            description="Look back on good times, at your own pace.",
            # What both ways share; what each one is like is on its own card.
            instructions=(
                "There are no right or wrong answers. Say as much or as little "
                "as you like, and skip anything you would rather not talk about."
            ),
            levels_prompt="Choose how to play:",
            estimated_minutes=8,
            supports=["reminiscence", "conversation", "wellbeing"],
            icon_url=ICON_URL,
            uses_gemini=False,
            requires_images=False,
            levels=[
                GameLevel(
                    id="words",
                    label="In words",
                    description="Type your answers to a few gentle questions. Your answers are never saved.",
                    preferences={"mode": "words"},
                ),
                GameLevel(
                    id="pictures",
                    label="With pictures",
                    description="Talk about pictures of everyday things from the past. Good to share with someone you care for. Nothing to type.",
                    preferences={"mode": "pictures"},
                ),
            ],
        )

    async def create_initial_state(
        self,
        *,
        user_id: str,
        preferences: dict[str, Any],
        recently_seen: Sequence[str] = (),
    ) -> dict[str, Any]:
        mode = preferences.get("mode", "words")
        if mode not in MODES:
            raise ValueError(f"mode must be one of {', '.join(MODES)}.")
        pool = PICTURES_BY_ID if mode == "pictures" else PROMPTS_BY_ID
        default = DEFAULT_PICTURE_COUNT if mode == "pictures" else DEFAULT_TOPIC_COUNT
        topic_count = preferences.get("topic_count", default)
        if (
            not isinstance(topic_count, int)
            or isinstance(topic_count, bool)
            or not 1 <= topic_count <= len(pool)
        ):
            raise ValueError(f"topic_count must be between 1 and {len(pool)}.")
        return MemoryLaneState(
            mode=mode,
            prompt_ids=pick_fresh(pool, topic_count, recently_seen),
        ).model_dump()

    def seen_item_ids(self, state: dict[str, Any]) -> list[str]:
        return reached(state["prompt_ids"], state.get("current_index", 0), bool(state.get("finished")))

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

        if current.finished and current.mode == "pictures":
            looked = current.current_index
            again = "You can visit Memory Lane again any time."
            if not current.cancelled:
                message = f"That was the last picture. Thank you for looking at them together. {again}"
            elif looked:
                pictures = "picture" if looked == 1 else "pictures"
                message = f"We stopped after {looked} {pictures}. Thank you for looking at them together. {again}"
            else:
                message = f"We stopped here. {again}"
            return GameView(
                type="summary",
                title="Memory Lane",
                message=message,
                can_skip=False,
                can_pause=False,
                can_end=False,
                progress_text="Finished",
            )

        if current.mode == "pictures":
            picture = PICTURES_BY_ID[current.prompt_ids[current.current_index]]
            last = current.current_index + 1 == total
            return GameView(
                type="choice",
                title="Memory Lane",
                message=picture["prompt"],
                image_url=f"{PICTURE_BASE_URL}/{picture['image']}",
                image_alt=picture["alt"],
                talking_points=picture["talking_points"],
                options=[GameOption(id=NEXT_OPTION, label="Finish" if last else "Next picture")],
                # "Next picture" already moves on: a Skip beside it would do the same.
                can_skip=False,
                progress_text=f"Picture {current.current_index + 1} of {total}",
                progress_done=current.current_index,
                progress_total=total,
            )

        if current.finished:
            if current.cancelled:
                message = "We stopped here. You can visit Memory Lane again any time."
                if current.answers_shared:
                    message = f"Thank you for the memories you shared. {message}"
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
        return GameView(
            type="text_input",
            title="Memory Lane",
            message=question,
            # An acknowledgement ("Thank you for sharing that."): never right or wrong.
            feedback=current.feedback,
            allow_text_input=True,
            input_multiline=True,
            input_placeholder="Type as much or as little as you like",
            progress_text=f"Memory {current.current_index + 1} of {total}",
            progress_done=current.current_index,
            progress_total=total,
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
        if current.mode == "pictures":
            # Only "Next picture" (or skip, the same): nothing is typed.
            if action.type == "skip" or (action.type == "choose" and action.option_id == NEXT_OPTION):
                current.feedback = None
                return self._next_topic(current).model_dump()
            raise ValueError("That action is not supported by Memory Lane's pictures.")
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
