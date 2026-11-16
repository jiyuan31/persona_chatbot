from collections.abc import Sequence
import json
import os
import random
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, ValidationError, model_validator

from ...core.base import GamePlugin
from ...core.variety import pick_fresh, reached
from ...core.progress import result_marks, stopped_message
from ...core.models import (
    GameAction,
    GameDefinition,
    GameLevel,
    GameOption,
    GameView,
)


MEDIA_BASE_URL = os.getenv(
    "MEDIA_BASE_URL",
    "http://localhost:8000/media",
).rstrip("/")
ICON_URL = f"{MEDIA_BASE_URL}/games/everyday-maths/icon.svg"

CONTENT_PATH = Path(__file__).with_name("content.json")
QUESTIONS = json.loads(CONTENT_PATH.read_text(encoding="utf-8"))
QUESTIONS_BY_ID = {question["id"]: question for question in QUESTIONS}
LEVELS = ("gentle", "harder")
DEFAULT_LEVEL = "gentle"
DEFAULT_QUESTION_COUNT = 5


class EverydayMathsState(BaseModel):
    level: str
    question_ids: list[str] = Field(min_length=1)
    # Choice order shuffled once, so a resumed game looks the same.
    option_orders: list[list[str]] = Field(min_length=1)
    current_index: int = Field(default=0, ge=0)
    responses: list[dict[str, Any]] = Field(default_factory=list)
    feedback: str | None = None
    # Whether that feedback is for a right answer (shown with a tick), a wrong
    # one, or neither (a skip, an acknowledgement): GameView.feedback_correct.
    feedback_correct: bool | None = None
    finished: bool = False
    cancelled: bool = False

    @model_validator(mode="after")
    def validate_questions(self):
        if self.level not in LEVELS:
            raise ValueError("Unknown level.")
        if len(self.question_ids) != len(self.option_orders):
            raise ValueError("Every question needs an option order.")
        for question_id, order in zip(self.question_ids, self.option_orders):
            question = QUESTIONS_BY_ID.get(question_id)
            if question is None or question["level"] != self.level:
                raise ValueError("The game references an unknown question.")
            if sorted(order) != sorted(o["id"] for o in question["options"]):
                raise ValueError("A question's option order does not match its options.")
        if self.current_index > len(self.question_ids):
            raise ValueError("The game position is invalid.")
        return self


class EverydayMathsGame(GamePlugin):
    @property
    def definition(self) -> GameDefinition:
        return GameDefinition(
            id="everyday_maths",
            version=1,
            title="Everyday Maths",
            description="Shopping and time maths.",
            instructions=(
                "Choose the answer you think is right. Take your time, and "
                "use pen and paper if you like. You can skip, pause or stop "
                "whenever you like."
            ),
            estimated_minutes=5,
            supports=["numeracy", "everyday_skills", "attention"],
            icon_url=ICON_URL,
            uses_gemini=False,
            requires_images=False,
            levels=[
                GameLevel(
                    id="gentle",
                    # "Easy" / "Harder": one word each, a pair, and "Easy" as in
                    # Picture Matching ("Gentle" / "A bit harder" read unevenly).
                    label="Easy",
                    description="Whole numbers and simple sums",
                    preferences={"level": "gentle"},
                ),
                GameLevel(
                    id="harder",
                    label="Harder",
                    description="Money with cents, percentages and times",
                    preferences={"level": "harder"},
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
        level = preferences.get("level", DEFAULT_LEVEL)
        if level not in LEVELS:
            raise ValueError(f"level must be one of {', '.join(LEVELS)}.")
        pool = [q["id"] for q in QUESTIONS if q["level"] == level]
        question_count = preferences.get("question_count", DEFAULT_QUESTION_COUNT)
        if (
            not isinstance(question_count, int)
            or isinstance(question_count, bool)
            or not 1 <= question_count <= len(pool)
        ):
            raise ValueError(f"question_count must be between 1 and {len(pool)}.")
        question_ids = pick_fresh(pool, question_count, recently_seen)
        option_orders = []
        for question_id in question_ids:
            order = [o["id"] for o in QUESTIONS_BY_ID[question_id]["options"]]
            random.shuffle(order)
            option_orders.append(order)
        return EverydayMathsState(
            level=level,
            question_ids=question_ids,
            option_orders=option_orders,
        ).model_dump()

    def seen_item_ids(self, state: dict[str, Any]) -> list[str]:
        return reached(state["question_ids"], state.get("current_index", 0), bool(state.get("finished")))

    async def validate_state(self, state: dict[str, Any]) -> dict[str, Any]:
        try:
            return EverydayMathsState.model_validate(state).model_dump()
        except ValidationError as exc:
            raise ValueError("The saved Everyday Maths game is invalid.") from exc

    async def render(
        self,
        *,
        state: dict[str, Any],
        user_context: dict[str, Any],
    ) -> GameView:
        current = EverydayMathsState.model_validate(state)
        total = len(current.question_ids)

        if current.finished:
            correct = sum(response["correct"] for response in current.responses)
            if current.cancelled:
                message = stopped_message(
                    "We stopped the game.",
                    answered=len(current.responses),
                    right=correct,
                    noun="question",
                    nouns="questions",
                )
            else:
                message = f"You got {correct} of {total} right. Thanks for playing!"
            return GameView(
                type="summary",
                title="Everyday Maths",
                message=message,
                feedback=None if current.cancelled else current.feedback,
                feedback_correct=None if current.cancelled else current.feedback_correct,
                can_skip=False,
                can_pause=False,
                can_end=False,
                progress_text="Finished",
                result_marks=result_marks(
                    current.question_ids,
                    current.responses,
                    key="question_id",
                    reached=current.current_index if current.cancelled else len(current.question_ids),
                ),
                # A skipped question is not correct, so skipping rules out perfect.
                perfect_score=not current.cancelled and correct == total,
            )

        question = QUESTIONS_BY_ID[current.question_ids[current.current_index]]
        labels = {o["id"]: o["label"] for o in question["options"]}
        return GameView(
            type="choice",
            title="Everyday Maths",
            message=question["question"],
            feedback=current.feedback,
            feedback_correct=current.feedback_correct,
            options=[
                GameOption(id=option_id, label=labels[option_id])
                for option_id in current.option_orders[current.current_index]
            ],
            progress_text=f"Question {current.current_index + 1} of {total}",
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
        current = EverydayMathsState.model_validate(state)
        if current.finished:
            raise ValueError("This game is already finished.")

        if action.type == "end":
            current.finished = True
            current.cancelled = True
            current.feedback = None
            current.feedback_correct = None
            return current.model_dump()
        if action.type in {"pause", "resume", "start"}:
            return current.model_dump()

        question = QUESTIONS_BY_ID[current.question_ids[current.current_index]]
        labels = {o["id"]: o["label"] for o in question["options"]}
        answer = labels[question["answer"]]
        if action.type == "skip":
            current.feedback = f"We skipped that one. The answer was {answer}. {question['explanation']}"
            current.feedback_correct = None
            return self._advance(current).model_dump()
        if action.type != "choose":
            raise ValueError("That action is not supported by this game.")
        if action.option_id not in labels:
            raise ValueError("That is not one of the available choices.")

        correct = action.option_id == question["answer"]
        current.responses.append(
            {
                "question_id": question["id"],
                "selected_option_id": action.option_id,
                "correct": correct,
            }
        )
        if correct:
            current.feedback = f"That’s right! {question['explanation']}"
        else:
            current.feedback = f"Good try. The answer is {answer}. {question['explanation']}"
        current.feedback_correct = correct
        return self._advance(current).model_dump()

    @staticmethod
    def _advance(state: EverydayMathsState) -> EverydayMathsState:
        state.current_index += 1
        if state.current_index >= len(state.question_ids):
            state.finished = True
        return state
