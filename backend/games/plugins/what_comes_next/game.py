"""What Comes Next?: finish a sequence (days, months, numbers, letters,
patterns). Step-by-step thinking with one clear answer, at two levels."""

from collections.abc import Sequence
import json
import os
import random
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, ValidationError, model_validator

from ...core.base import GamePlugin
from ...core.reactions import missed_answer, right_answer, run_of_right
from ...core.models import GameAction, GameDefinition, GameLevel, GameOption, GameView
from ...core.progress import result_marks, stopped_message
from ...core.variety import pick_fresh, reached


MEDIA_BASE_URL = os.getenv(
    "MEDIA_BASE_URL",
    "http://localhost:8000/media",
).rstrip("/")
GAMES_MEDIA_URL = f"{MEDIA_BASE_URL}/games"
ICON_URL = f"{GAMES_MEDIA_URL}/what-comes-next/icon.svg"

CONTENT_PATH = Path(__file__).with_name("content.json")
PUZZLES = json.loads(CONTENT_PATH.read_text(encoding="utf-8"))
PUZZLES_BY_ID = {puzzle["id"]: puzzle for puzzle in PUZZLES}
LEVELS = ("gentle", "harder")
DEFAULT_LEVEL = "gentle"
DEFAULT_PUZZLE_COUNT = 5


class WhatComesNextState(BaseModel):
    level: str
    puzzle_ids: list[str] = Field(min_length=1)
    # Choice order shuffled once, so a resumed game looks the same.
    option_orders: list[list[str]] = Field(min_length=1)
    current_index: int = Field(default=0, ge=0)
    responses: list[dict[str, Any]] = Field(default_factory=list)
    feedback: str | None = None
    feedback_correct: bool | None = None
    finished: bool = False
    cancelled: bool = False

    @model_validator(mode="after")
    def validate_puzzles(self):
        if self.level not in LEVELS:
            raise ValueError("Unknown level.")
        if len(self.puzzle_ids) != len(self.option_orders):
            raise ValueError("Every puzzle needs an option order.")
        for puzzle_id, order in zip(self.puzzle_ids, self.option_orders):
            puzzle = PUZZLES_BY_ID.get(puzzle_id)
            if puzzle is None or puzzle["level"] != self.level:
                raise ValueError("The game references an unknown puzzle.")
            if sorted(order) != sorted(o["id"] for o in puzzle["options"]):
                raise ValueError("A puzzle's option order does not match its options.")
        if self.current_index > len(self.puzzle_ids):
            raise ValueError("The game position is invalid.")
        return self


class WhatComesNextGame(GamePlugin):
    @property
    def definition(self) -> GameDefinition:
        return GameDefinition(
            id="what_comes_next",
            version=1,
            title="What Comes Next?",
            description="Finish the pattern.",
            instructions=(
                "Look at the list and choose what comes next. Take your time. "
                "You can skip, pause or stop whenever you like."
            ),
            estimated_minutes=4,
            supports=["reasoning", "sequencing", "attention"],
            icon_url=ICON_URL,
            uses_gemini=False,
            requires_images=False,
            levels=[
                GameLevel(
                    id="gentle",
                    label="Easy",
                    description="Days, months, counting and simple patterns",
                    preferences={"level": "gentle"},
                ),
                GameLevel(
                    id="harder",
                    label="Harder",
                    description="Doubling, skipping and growing steps",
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
        pool = [p["id"] for p in PUZZLES if p["level"] == level]
        count = preferences.get("puzzle_count", DEFAULT_PUZZLE_COUNT)
        if not isinstance(count, int) or isinstance(count, bool) or not 1 <= count <= len(pool):
            raise ValueError(f"puzzle_count must be between 1 and {len(pool)}.")
        puzzle_ids = pick_fresh(pool, count, recently_seen)
        option_orders = []
        for puzzle_id in puzzle_ids:
            order = [o["id"] for o in PUZZLES_BY_ID[puzzle_id]["options"]]
            random.shuffle(order)
            option_orders.append(order)
        return WhatComesNextState(
            level=level,
            puzzle_ids=puzzle_ids,
            option_orders=option_orders,
        ).model_dump()

    def seen_item_ids(self, state: dict[str, Any]) -> list[str]:
        return reached(state["puzzle_ids"], state.get("current_index", 0), bool(state.get("finished")))

    async def validate_state(self, state: dict[str, Any]) -> dict[str, Any]:
        try:
            return WhatComesNextState.model_validate(state).model_dump()
        except ValidationError as exc:
            raise ValueError("The saved What Comes Next game is invalid.") from exc

    async def render(
        self,
        *,
        state: dict[str, Any],
        user_context: dict[str, Any],
    ) -> GameView:
        current = WhatComesNextState.model_validate(state)
        total = len(current.puzzle_ids)

        if current.finished:
            correct = sum(response["correct"] for response in current.responses)
            if current.cancelled:
                message = stopped_message(
                    "We stopped the game.",
                    answered=len(current.responses),
                    right=correct,
                    noun="pattern",
                    nouns="patterns",
                    verb="tried",
                )
            else:
                message = f"You finished {correct} of {total} patterns. Thanks for playing!"
            return GameView(
                type="summary",
                title="What Comes Next?",
                message=message,
                feedback=None if current.cancelled else current.feedback,
                feedback_correct=None if current.cancelled else current.feedback_correct,
                can_skip=False,
                can_pause=False,
                can_end=False,
                progress_text="Finished",
                result_marks=result_marks(
                    current.puzzle_ids,
                    current.responses,
                    key="puzzle_id",
                    reached=current.current_index if current.cancelled else total,
                ),
                perfect_score=not current.cancelled and correct == total,
            )

        puzzle = PUZZLES_BY_ID[current.puzzle_ids[current.current_index]]
        labels = {o["id"]: o["label"] for o in puzzle["options"]}
        # Colours, shapes and arrows are shown as pictures, each with its
        # word (for anyone who cannot tell red from green): a pattern is
        # easier seen than read.
        pictures = puzzle.get("pictures")
        if pictures:
            words = [word.strip().capitalize() for word in puzzle["sequence"].split(",")]
            return GameView(
                type="image_choice",
                title="What Comes Next?",
                message="What comes next?",
                sequence=[
                    GameOption(id=f"step-{n}", label=word, image_url=f"{GAMES_MEDIA_URL}/{pictures[word]}")
                    for n, word in enumerate(words)
                ],
                feedback=current.feedback,
                feedback_correct=current.feedback_correct,
                options=[
                    GameOption(
                        id=option_id,
                        label=labels[option_id],
                        image_url=f"{GAMES_MEDIA_URL}/{pictures[labels[option_id]]}",
                    )
                    for option_id in current.option_orders[current.current_index]
                ],
                progress_text=f"Pattern {current.current_index + 1} of {total}",
                progress_done=current.current_index,
                progress_total=total,
            )
        return GameView(
            type="choice",
            title="What Comes Next?",
            # The list on its own line, then the question.
            message=f"{puzzle['sequence']}, …\nWhat comes next?",
            feedback=current.feedback,
            feedback_correct=current.feedback_correct,
            options=[
                GameOption(id=option_id, label=labels[option_id])
                for option_id in current.option_orders[current.current_index]
            ],
            progress_text=f"Pattern {current.current_index + 1} of {total}",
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
        current = WhatComesNextState.model_validate(state)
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

        puzzle = PUZZLES_BY_ID[current.puzzle_ids[current.current_index]]
        labels = {o["id"]: o["label"] for o in puzzle["options"]}
        answer = labels[puzzle["answer"]]
        if action.type == "skip":
            current.feedback = f"We skipped that one. Next was {answer}. {puzzle['explanation']}"
            current.feedback_correct = None
            return self._advance(current).model_dump()
        if action.type != "choose":
            raise ValueError("That action is not supported by this game.")
        if action.option_id not in labels:
            raise ValueError("That is not one of the available choices.")

        correct = action.option_id == puzzle["answer"]
        current.responses.append(
            {"puzzle_id": puzzle["id"], "selected_option_id": action.option_id, "correct": correct}
        )
        if correct:
            lead = right_answer(user_context, previous=current.feedback, run=run_of_right(current.responses))
        else:
            lead = f"{missed_answer(user_context, previous=current.feedback)} Next comes {answer}."
        current.feedback = f"{lead} {puzzle['explanation']}"
        current.feedback_correct = correct
        return self._advance(current).model_dump()

    @staticmethod
    def _advance(state: WhatComesNextState) -> WhatComesNextState:
        state.current_index += 1
        if state.current_index >= len(state.puzzle_ids):
            state.finished = True
        return state
