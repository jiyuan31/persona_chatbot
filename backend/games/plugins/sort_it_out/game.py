"""Sort It Out: one picture at a time, put it in one of two groups ("Fruit
or vegetable?"), or on the harder level one of three ("Fur, feathers or
fins?"). A calm, steady rhythm: the same buttons, in the same places, for
every picture of a game."""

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
from ...core.variety import pick_fresh


MEDIA_BASE_URL = os.getenv(
    "MEDIA_BASE_URL",
    "http://localhost:8000/media",
).rstrip("/")
GAMES_MEDIA_URL = f"{MEDIA_BASE_URL}/games"
ICON_URL = f"{GAMES_MEDIA_URL}/sort-it-out/icon.svg"

CONTENT_PATH = Path(__file__).with_name("content.json")
THEMES = json.loads(CONTENT_PATH.read_text(encoding="utf-8"))
THEMES_BY_ID = {theme["id"]: theme for theme in THEMES}
# At most this many pictures a game; a theme with fewer uses them all.
MAX_ITEMS = 8
# Harder: three groups, three pictures from each, so every group comes up.
PER_GROUP_HARDER = 3
LEVELS = ("easy", "harder")
DEFAULT_LEVEL = "easy"


def _items(theme: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["id"]: item for item in theme["items"]}


class SortItOutState(BaseModel):
    # Games saved before levels were all two-group themes.
    level: str = DEFAULT_LEVEL
    theme_id: str
    # The pictures in the order shown, shuffled once so a resumed game looks the same.
    item_ids: list[str] = Field(min_length=1)
    current_index: int = Field(default=0, ge=0)
    responses: list[dict[str, Any]] = Field(default_factory=list)
    feedback: str | None = None
    feedback_correct: bool | None = None
    finished: bool = False
    cancelled: bool = False

    @model_validator(mode="after")
    def validate_items(self):
        theme = THEMES_BY_ID.get(self.theme_id)
        if self.level not in LEVELS or theme is None or theme.get("level", DEFAULT_LEVEL) != self.level:
            raise ValueError("The game references an unknown theme.")
        known = _items(theme)
        if len(set(self.item_ids)) != len(self.item_ids) or any(i not in known for i in self.item_ids):
            raise ValueError("The game references unknown pictures.")
        if self.current_index > len(self.item_ids):
            raise ValueError("The game position is invalid.")
        return self


class SortItOutGame(GamePlugin):
    @property
    def definition(self) -> GameDefinition:
        return GameDefinition(
            id="sort_it_out",
            version=1,
            title="Sort It Out",
            description="Put each picture in its group.",
            instructions=(
                "One picture at a time: choose which group it belongs to. "
                "Take your time. You can skip, pause or stop whenever you like."
            ),
            estimated_minutes=3,
            supports=["categorisation", "attention", "language"],
            icon_url=ICON_URL,
            uses_gemini=False,
            requires_images=True,
            levels=[
                GameLevel(
                    id="easy",
                    label="Easy",
                    description="Two groups to sort into",
                    preferences={"level": "easy"},
                ),
                GameLevel(
                    id="harder",
                    label="Harder",
                    description="Three groups to sort into",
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
        theme_id = preferences.get("theme")
        if theme_id is None:
            level = preferences.get("level", DEFAULT_LEVEL)
            if level not in LEVELS:
                raise ValueError(f"level must be one of {', '.join(LEVELS)}.")
            pool = [t["id"] for t in THEMES if t.get("level", DEFAULT_LEVEL) == level]
            # A theme this player has not sorted lately.
            theme_id = pick_fresh(pool, 1, recently_seen)[0]
        elif theme_id not in THEMES_BY_ID:
            raise ValueError("Unknown theme.")
        theme = THEMES_BY_ID[theme_id]
        level = theme.get("level", DEFAULT_LEVEL)
        if level == "harder":
            item_ids = []
            for group in theme["groups"]:
                members = [i["id"] for i in theme["items"] if i["group"] == group["id"]]
                item_ids += random.sample(members, min(PER_GROUP_HARDER, len(members)))
        else:
            item_ids = list(_items(theme))
            random.shuffle(item_ids)
            item_ids = item_ids[:MAX_ITEMS]
        random.shuffle(item_ids)
        return SortItOutState(level=level, theme_id=theme_id, item_ids=item_ids).model_dump()

    def best_key(self, state: dict[str, Any]) -> str:
        # A game saved before levels was an easy one.
        return str(state.get("level") or DEFAULT_LEVEL)

    def seen_item_ids(self, state: dict[str, Any]) -> list[str]:
        # A game is one theme: that is what to vary next time.
        return [state["theme_id"]]

    async def validate_state(self, state: dict[str, Any]) -> dict[str, Any]:
        try:
            return SortItOutState.model_validate(state).model_dump()
        except ValidationError as exc:
            raise ValueError("The saved Sort It Out game is invalid.") from exc

    async def render(
        self,
        *,
        state: dict[str, Any],
        user_context: dict[str, Any],
    ) -> GameView:
        current = SortItOutState.model_validate(state)
        theme = THEMES_BY_ID[current.theme_id]
        total = len(current.item_ids)

        if current.finished:
            correct = sum(response["correct"] for response in current.responses)
            if current.cancelled:
                message = stopped_message(
                    "We stopped the game.",
                    answered=len(current.responses),
                    right=correct,
                    noun="picture",
                    nouns="pictures",
                    verb="sorted",
                )
            else:
                message = f"You sorted {correct} of {total} pictures into the right group. Thanks for playing!"
            return GameView(
                type="summary",
                title="Sort It Out",
                message=message,
                feedback=None if current.cancelled else current.feedback,
                feedback_correct=None if current.cancelled else current.feedback_correct,
                can_skip=False,
                can_pause=False,
                can_end=False,
                progress_text="Finished",
                result_marks=result_marks(
                    current.item_ids,
                    current.responses,
                    key="item_id",
                    reached=current.current_index if current.cancelled else total,
                ),
                perfect_score=not current.cancelled and correct == total,
            )

        item = _items(theme)[current.item_ids[current.current_index]]
        return GameView(
            type="choice",
            title="Sort It Out",
            # Its name, then the question: the word helps where a small
            # picture is not clear on its own (a potato).
            message=f"{item['label']}\n{theme['question']}",
            image_url=f"{GAMES_MEDIA_URL}/{item['image']}",
            image_alt=item["label"],
            feedback=current.feedback,
            feedback_correct=current.feedback_correct,
            # The same two buttons, in the same order, for every picture.
            options=[GameOption(id=group["id"], label=group["label"]) for group in theme["groups"]],
            progress_text=f"Picture {current.current_index + 1} of {total}",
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
        current = SortItOutState.model_validate(state)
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

        theme = THEMES_BY_ID[current.theme_id]
        item = _items(theme)[current.item_ids[current.current_index]]
        if action.type == "skip":
            current.feedback = f"We skipped that one. {item['says']}"
            current.feedback_correct = None
            return self._advance(current).model_dump()
        if action.type != "choose":
            raise ValueError("That action is not supported by this game.")
        if action.option_id not in {group["id"] for group in theme["groups"]}:
            raise ValueError("That is not one of the available choices.")

        correct = action.option_id == item["group"]
        current.responses.append({"item_id": item["id"], "selected_group": action.option_id, "correct": correct})
        if correct:
            lead = right_answer(user_context, previous=current.feedback, run=run_of_right(current.responses))
        else:
            lead = missed_answer(user_context, previous=current.feedback)
        current.feedback = f"{lead} {item['says']}"
        current.feedback_correct = correct
        return self._advance(current).model_dump()

    @staticmethod
    def _advance(state: SortItOutState) -> SortItOutState:
        state.current_index += 1
        if state.current_index >= len(state.item_ids):
            state.finished = True
        return state
