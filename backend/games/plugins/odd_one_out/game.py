from collections.abc import Sequence
import json
import os
import random
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, ValidationError, model_validator

from ...core.base import GamePlugin
from ...core.reactions import missed_answer, right_answer, run_of_right
from ...core.variety import pick_fresh, reached
from ...core.progress import result_marks, stopped_message
from ...core.models import GameAction, GameDefinition, GameLevel, GameOption, GameView


MEDIA_BASE_URL = os.getenv(
    "MEDIA_BASE_URL",
    "http://localhost:8000/media",
).rstrip("/")
GAMES_MEDIA_URL = f"{MEDIA_BASE_URL}/games"
ICON_URL = f"{GAMES_MEDIA_URL}/odd-one-out/icon.svg"

CONTENT_PATH = Path(__file__).with_name("content.json")
ROUNDS = json.loads(CONTENT_PATH.read_text(encoding="utf-8"))
ROUNDS_BY_ID = {round_["id"]: round_ for round_ in ROUNDS}
DEFAULT_ROUND_COUNT = 5
# Easy: three alike and one from somewhere else entirely (a chair among
# fruit). Harder: all four alike in kind, one different in a small way (the
# yellow one among red fruit), so it takes a closer look.
LEVELS = ("easy", "harder")
DEFAULT_LEVEL = "easy"


class OddOneOutState(BaseModel):
    # Games saved before levels were all easy rounds.
    level: str = DEFAULT_LEVEL
    round_ids: list[str] = Field(min_length=1)
    # The item order shown for each round, shuffled once so a resumed game looks the same.
    item_orders: list[list[str]] = Field(min_length=1)
    current_index: int = Field(default=0, ge=0)
    responses: list[dict[str, Any]] = Field(default_factory=list)
    feedback: str | None = None
    # Whether that feedback is for a right answer (shown with a tick), a wrong
    # one, or neither (a skip, an acknowledgement): GameView.feedback_correct.
    feedback_correct: bool | None = None
    finished: bool = False
    cancelled: bool = False

    @model_validator(mode="after")
    def validate_rounds(self):
        if self.level not in LEVELS:
            raise ValueError("Unknown level.")
        if len(self.round_ids) != len(self.item_orders):
            raise ValueError("Every round needs an item order.")
        for round_id, order in zip(self.round_ids, self.item_orders):
            round_ = ROUNDS_BY_ID.get(round_id)
            if round_ is None or round_.get("level", DEFAULT_LEVEL) != self.level:
                raise ValueError("The game references an unknown round.")
            if sorted(order) != sorted(item["id"] for item in round_["items"]):
                raise ValueError("A round's item order does not match its items.")
        if self.current_index > len(self.round_ids):
            raise ValueError("The game position is invalid.")
        return self


class OddOneOutGame(GamePlugin):
    @property
    def definition(self) -> GameDefinition:
        return GameDefinition(
            id="odd_one_out",
            version=1,
            title="Odd One Out",
            description="Spot the different one.",
            instructions=(
                "Look at the four choices and pick the one that is different. "
                "There is no time limit, and you can skip, pause or stop "
                "whenever you like."
            ),
            estimated_minutes=4,
            supports=["reasoning", "categorisation", "language"],
            icon_url=ICON_URL,
            uses_gemini=False,
            requires_images=True,
            levels=[
                GameLevel(
                    id="easy",
                    label="Easy",
                    description="One clearly doesn't belong",
                    preferences={"level": "easy"},
                ),
                GameLevel(
                    id="harder",
                    label="Harder",
                    description="All four are alike: spot the small difference",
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
        pool = [r["id"] for r in ROUNDS if r.get("level", DEFAULT_LEVEL) == level]
        round_count = preferences.get("round_count", DEFAULT_ROUND_COUNT)
        if (
            not isinstance(round_count, int)
            or isinstance(round_count, bool)
            or not 1 <= round_count <= len(pool)
        ):
            raise ValueError(
                f"round_count must be between 1 and {len(pool)}."
            )
        round_ids = pick_fresh(pool, round_count, recently_seen)
        item_orders = []
        for round_id in round_ids:
            order = [item["id"] for item in ROUNDS_BY_ID[round_id]["items"]]
            random.shuffle(order)
            item_orders.append(order)
        return OddOneOutState(
            level=level,
            round_ids=round_ids,
            item_orders=item_orders,
        ).model_dump()

    def best_key(self, state: dict[str, Any]) -> str:
        # A game saved before levels was an easy one.
        return str(state.get("level") or DEFAULT_LEVEL)

    def seen_item_ids(self, state: dict[str, Any]) -> list[str]:
        return reached(state["round_ids"], state.get("current_index", 0), bool(state.get("finished")))

    async def validate_state(self, state: dict[str, Any]) -> dict[str, Any]:
        try:
            return OddOneOutState.model_validate(state).model_dump()
        except ValidationError as exc:
            raise ValueError("The saved Odd One Out game is invalid.") from exc

    async def render(
        self,
        *,
        state: dict[str, Any],
        user_context: dict[str, Any],
    ) -> GameView:
        current = OddOneOutState.model_validate(state)
        total = len(current.round_ids)

        if current.finished:
            correct = sum(response["correct"] for response in current.responses)
            if current.cancelled:
                message = stopped_message(
                    "We stopped the game.",
                    answered=len(current.responses),
                    right=correct,
                    noun="round",
                    nouns="rounds",
                )
            else:
                message = (
                    f"You spotted {correct} of {total} odd ones out. "
                    "Thanks for playing!"
                )
            return GameView(
                type="summary",
                title="Odd One Out",
                message=message,
                feedback=None if current.cancelled else current.feedback,
                feedback_correct=None if current.cancelled else current.feedback_correct,
                can_skip=False,
                can_pause=False,
                can_end=False,
                progress_text="Finished",
                result_marks=result_marks(
                    current.round_ids,
                    current.responses,
                    key="round_id",
                    reached=current.current_index if current.cancelled else len(current.round_ids),
                ),
                # A skipped round is not correct, so skipping rules out perfect.
                perfect_score=not current.cancelled and correct == total,
            )

        round_ = ROUNDS_BY_ID[current.round_ids[current.current_index]]
        items = {item["id"]: item for item in round_["items"]}
        order = current.item_orders[current.current_index]
        # Every item has a picture (paths are relative to media/games), shown
        # with its word underneath. A round without pictures falls back to words.
        is_picture_round = all(item.get("image") for item in round_["items"])

        options = [
            GameOption(
                id=item_id,
                label=items[item_id]["label"],
                image_url=(
                    f"{GAMES_MEDIA_URL}/{items[item_id]['image']}"
                    if is_picture_round
                    else None
                ),
            )
            for item_id in order
        ]
        return GameView(
            type="image_choice" if is_picture_round else "choice",
            title="Odd One Out",
            message=(
                "Which one does not belong? They are all alike, so look closely."
                if current.level == "harder"
                else "Which one does not belong?"
            ),
            feedback=current.feedback,
            feedback_correct=current.feedback_correct,
            options=options,
            progress_text=f"Round {current.current_index + 1} of {total}",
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
        current = OddOneOutState.model_validate(state)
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

        round_ = ROUNDS_BY_ID[current.round_ids[current.current_index]]
        labels = {item["id"]: item["label"] for item in round_["items"]}
        if action.type == "skip":
            current.feedback = (
                f"We skipped that one. The odd one out was "
                f"{labels[round_['answer']].lower()}."
            )
            current.feedback_correct = None
            return self._advance(current).model_dump()
        if action.type != "choose":
            raise ValueError("That action is not supported by this game.")
        if action.option_id not in labels:
            raise ValueError("That is not one of the available choices.")

        correct = action.option_id == round_["answer"]
        current.responses.append(
            {
                "round_id": round_["id"],
                "selected_item_id": action.option_id,
                "correct": correct,
            }
        )
        if correct:
            lead = right_answer(user_context, previous=current.feedback, run=run_of_right(current.responses))
        else:
            lead = (
                f"{missed_answer(user_context, previous=current.feedback)} "
                f"The odd one out was {labels[round_['answer']].lower()}."
            )
        current.feedback = f"{lead} {round_['explanation']}"
        current.feedback_correct = correct
        return self._advance(current).model_dump()

    @staticmethod
    def _advance(state: OddOneOutState) -> OddOneOutState:
        state.current_index += 1
        if state.current_index >= len(state.round_ids):
            state.finished = True
        return state
