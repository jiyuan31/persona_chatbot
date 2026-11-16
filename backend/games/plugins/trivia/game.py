from collections.abc import Sequence
import json
import os
import random
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from ...core.base import GamePlugin
from ...core.variety import pick_fresh, reached
from ...core.models import GameAction, GameDefinition, GameOption, GameView
from ...core.progress import result_marks, stopped_message


MEDIA_BASE_URL = os.getenv(
    "MEDIA_BASE_URL",
    "http://localhost:8000/media",
).rstrip("/")
ICON_URL = f"{MEDIA_BASE_URL}/games/friendly-quiz/icon.svg"

CONTENT_PATH = Path(__file__).with_name("content.json")
QUESTIONS = json.loads(CONTENT_PATH.read_text(encoding="utf-8"))
QUESTIONS_BY_ID = {question["id"]: question for question in QUESTIONS}
DEFAULT_QUESTION_COUNT = 5


class TriviaState(BaseModel):
    question_ids: list[str] = Field(min_length=1)
    current_index: int = Field(default=0, ge=0)
    responses: list[dict[str, Any]] = Field(default_factory=list)
    feedback: str | None = None
    # Whether that feedback is for a right answer (shown with a tick), a wrong
    # one, or neither (a skip, an acknowledgement): GameView.feedback_correct.
    feedback_correct: bool | None = None
    finished: bool = False
    cancelled: bool = False


class TriviaGame(GamePlugin):
    @property
    def definition(self) -> GameDefinition:
        return GameDefinition(
            id="friendly_trivia",
            version=1,
            title="Friendly Quiz",
            description="A quiz on familiar topics.",
            instructions=(
                "Choose an answer. There is no time limit, and you can "
                "pause or stop whenever you like."
            ),
            estimated_minutes=4,
            supports=["recall", "general_knowledge"],
            icon_url=ICON_URL,
            uses_gemini=False,
            requires_images=False,
        )

    async def create_initial_state(
        self,
        *,
        user_id: str,
        preferences: dict[str, Any],
        recently_seen: Sequence[str] = (),
    ) -> dict[str, Any]:
        # 5 questions fits the "about 4 minutes" in the definition.
        question_count = preferences.get("question_count", DEFAULT_QUESTION_COUNT)
        if (
            not isinstance(question_count, int)
            or isinstance(question_count, bool)
            or not 1 <= question_count <= len(QUESTIONS)
        ):
            raise ValueError("question_count is outside the supported range.")
        question_ids = pick_fresh(QUESTIONS_BY_ID, question_count, recently_seen)
        return TriviaState(question_ids=question_ids).model_dump()

    async def render(
        self,
        *,
        state: dict[str, Any],
        user_context: dict[str, Any],
    ) -> GameView:
        validated = TriviaState.model_validate(state)
        if validated.finished:
            correct_count = sum(
                response["correct"]
                for response in validated.responses
            )
            message = (
                "You finished this friendly quiz. "
                f"You answered {correct_count} correctly."
            )
            if validated.cancelled:
                message = stopped_message(
                    "We stopped the quiz.",
                    answered=len(validated.responses),
                    right=correct_count,
                    noun="question",
                    nouns="questions",
                )
            return GameView(
                type="summary",
                title="Thanks for playing",
                message=message,
                feedback=None if validated.cancelled else validated.feedback,
                feedback_correct=None if validated.cancelled else validated.feedback_correct,
                can_skip=False,
                can_pause=False,
                can_end=False,
                progress_text="Finished",
                result_marks=result_marks(
                    validated.question_ids,
                    validated.responses,
                    key="question_id",
                    reached=validated.current_index if validated.cancelled else len(validated.question_ids),
                ),
                perfect_score=(
                    not validated.cancelled
                    and correct_count == len(validated.question_ids)
                ),
            )

        question_id = validated.question_ids[validated.current_index]
        question = QUESTIONS_BY_ID[question_id]
        return GameView(
            type="choice",
            title="Friendly Quiz",
            message=question["question"],
            feedback=validated.feedback,
            feedback_correct=validated.feedback_correct,
            options=[
                GameOption(id=option["id"], label=option["label"])
                for option in question["options"]
            ],
            progress_text=(
                f"Question {validated.current_index + 1} of "
                f"{len(validated.question_ids)}"
            ),
            progress_done=validated.current_index,
            progress_total=len(validated.question_ids),
        )

    async def handle_action(
        self,
        *,
        state: dict[str, Any],
        action: GameAction,
        user_context: dict[str, Any],
    ) -> dict[str, Any]:
        current = TriviaState.model_validate(state)
        if current.finished:
            raise ValueError("This quiz is already finished.")

        if action.type == "end":
            current.finished = True
            current.cancelled = True
            current.feedback = None
            current.feedback_correct = None
            return current.model_dump()
        if action.type in {"pause", "resume", "start"}:
            return current.model_dump()
        if action.type == "skip":
            current.feedback = "We skipped that question."
            current.feedback_correct = None
            return self._advance(current).model_dump()
        if action.type != "choose":
            raise ValueError("That action is not supported by this quiz.")

        question = QUESTIONS_BY_ID[
            current.question_ids[current.current_index]
        ]
        allowed_ids = {option["id"] for option in question["options"]}
        if action.option_id not in allowed_ids:
            raise ValueError("That answer is not one of the available choices.")

        correct = action.option_id == question["answer"]
        current.responses.append(
            {
                "question_id": question["id"],
                "selected_option_id": action.option_id,
                "correct": correct,
            }
        )
        # A wrong answer says plainly what the answer was, as the other games do.
        answer_label = next(
            option["label"] for option in question["options"] if option["id"] == question["answer"]
        )
        current.feedback = (
            "That is correct. " if correct else f"Good try. The answer was {answer_label}. "
        ) + question["explanation"]
        current.feedback_correct = correct
        return self._advance(current).model_dump()

    def seen_item_ids(self, state: dict[str, Any]) -> list[str]:
        return reached(state["question_ids"], state.get("current_index", 0), bool(state.get("finished")))

    async def validate_state(self, state: dict[str, Any]) -> dict[str, Any]:
        try:
            validated = TriviaState.model_validate(state)
        except ValidationError as exc:
            raise ValueError("The saved quiz state is invalid.") from exc
        if any(question_id not in QUESTIONS_BY_ID for question_id in validated.question_ids):
            raise ValueError("The saved quiz references unknown content.")
        if validated.current_index > len(validated.question_ids):
            raise ValueError("The saved quiz position is invalid.")
        return validated.model_dump()

    @staticmethod
    def _advance(state: TriviaState) -> TriviaState:
        state.current_index += 1
        if state.current_index >= len(state.question_ids):
            state.finished = True
        return state