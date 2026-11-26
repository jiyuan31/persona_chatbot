"""Word search: find a theme's words hidden in a grid of letters. Tap a
word's first letter, then its last: no dragging, which is hard with a tremor
or a touchpad. Easy hides words across and down; Harder also corner to
corner, in a bigger grid. A hint lights up a word's first letter."""

import json
import os
import random
import string
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from ...core.base import GamePlugin
from ...core.models import GameAction, GameDefinition, GameLevel, GameOption, GameView
from ...core.reactions import missed_answer, right_answer, run_of_right
from ...core.variety import pick_fresh

MEDIA_BASE_URL = os.getenv("MEDIA_BASE_URL", "http://localhost:8000/media").rstrip("/")
ICON_URL = f"{MEDIA_BASE_URL}/games/word-search/icon.svg"

THEMES = json.loads(Path(__file__).with_name("content.json").read_text(encoding="utf-8"))
THEMES_BY_ID = {theme["id"]: theme for theme in THEMES}

# size: grid width and height; words: how many to find; directions: (row,
# column) steps; ways: said on screen beside the words (players did not
# know corner-to-corner words were possible until told).
LEVEL_RULES = {
    "easy": {
        "size": 8,
        "words": 5,
        "directions": ((0, 1), (1, 0)),
        "ways": "Words read across (left to right) or down.",
    },
    "harder": {
        "size": 10,
        "words": 7,
        "directions": ((0, 1), (1, 0), (1, 1), (-1, 1)),
        "ways": "Words read across, down, or corner to corner (diagonally).",
    },
}


class PlacedWord(BaseModel):
    word: str
    cells: list[int]


def _paths(size: int, length: int, directions) -> list[list[int]]:
    paths = []
    for row in range(size):
        for col in range(size):
            for dr, dc in directions:
                end_r, end_c = row + dr * (length - 1), col + dc * (length - 1)
                if 0 <= end_r < size and 0 <= end_c < size:
                    paths.append([(row + dr * k) * size + col + dc * k for k in range(length)])
    return paths


def _count(grid: list[str], size: int, word: str) -> int:
    """How many times ``word`` reads in a straight line, any way round."""
    every = ((0, 1), (1, 0), (1, 1), (-1, 1), (0, -1), (-1, 0), (-1, -1), (1, -1))
    return sum("".join(grid[i] for i in path) == word for path in _paths(size, len(word), every))


def build_grid(words: list[str], level: str, rng: random.Random) -> tuple[list[str], list[PlacedWord]]:
    """Hide ``words`` in a grid, each readable exactly once (a stray second
    copy in the filler letters would be rejected when tapped)."""
    rules = LEVEL_RULES[level]
    size = rules["size"]
    for _ in range(200):
        grid = [""] * (size * size)
        placed: list[PlacedWord] = []
        # Longest first: they are the hardest to fit.
        for word in sorted(words, key=len, reverse=True):
            options = [
                path for path in _paths(size, len(word), rules["directions"])
                if all(grid[i] in ("", word[k]) for k, i in enumerate(path))
            ]
            if not options:
                break
            path = rng.choice(options)
            for k, i in enumerate(path):
                grid[i] = word[k]
            placed.append(PlacedWord(word=word, cells=path))
        else:
            letters = [rng.choice(string.ascii_uppercase) if not c else c for c in grid]
            if all(_count(letters, size, w) == 1 for w in words):
                return letters, sorted(placed, key=lambda p: words.index(p.word))
    raise ValueError("Could not build a word search grid.")


class WordSearchState(BaseModel):
    level: Literal["easy", "harder"] = "easy"
    theme_id: str
    grid: list[str]
    words: list[PlacedWord]
    found: list[str] = Field(default_factory=list)
    # The first letter tapped, waiting for the last.
    first: int | None = None
    hinted: list[str] = Field(default_factory=list)
    responses: list[dict[str, Any]] = Field(default_factory=list)
    feedback: str | None = None
    feedback_correct: bool | None = None
    finished: bool = False
    cancelled: bool = False

    @model_validator(mode="after")
    def validate_grid(self):
        size = LEVEL_RULES[self.level]["size"]
        if self.theme_id not in THEMES_BY_ID or len(self.grid) != size * size:
            raise ValueError("The word search is invalid.")
        for placed in self.words:
            if "".join(self.grid[i] for i in placed.cells) != placed.word:
                raise ValueError("The word search is invalid.")
        names = {p.word for p in self.words}
        if not set(self.found) <= names or not set(self.hinted) <= names:
            raise ValueError("The word search is invalid.")
        if self.first is not None and not 0 <= self.first < len(self.grid):
            raise ValueError("The word search is invalid.")
        return self


def _line(start: int, end: int, size: int) -> list[int] | None:
    """The cells from ``start`` to ``end`` if they are in a straight line."""
    r1, c1, r2, c2 = start // size, start % size, end // size, end % size
    dr, dc = r2 - r1, c2 - c1
    steps = max(abs(dr), abs(dc))
    if steps == 0 or not (dr == 0 or dc == 0 or abs(dr) == abs(dc)):
        return None
    sr, sc = (dr > 0) - (dr < 0), (dc > 0) - (dc < 0)
    return [(r1 + sr * k) * size + c1 + sc * k for k in range(steps + 1)]


class WordSearchGame(GamePlugin):
    @property
    def definition(self) -> GameDefinition:
        return GameDefinition(
            id="word_search",
            version=1,
            title="Word Search",
            description="Find the hidden words.",
            instructions=(
                "Find each word from the list in the grid of letters. To mark a "
                "word, tap its first letter, then its last letter. On Easy, words "
                "read across or down; on Harder, also corner to corner. Stuck? "
                "Ask for a hint."
            ),
            estimated_minutes=6,
            supports=["language", "attention", "visual_search"],
            icon_url=ICON_URL,
            uses_gemini=False,
            requires_images=False,
            levels=[
                GameLevel(
                    id="easy",
                    label="Easy",
                    description="5 words, reading across or down",
                    preferences={"level": "easy"},
                ),
                GameLevel(
                    id="harder",
                    label="Harder",
                    description="7 words in a bigger grid, across, down or diagonally",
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
        level = preferences.get("level", "easy")
        if level not in LEVEL_RULES:
            raise ValueError(f"level must be one of {', '.join(LEVEL_RULES)}.")
        theme_id = pick_fresh(THEMES_BY_ID, 1, recently_seen)[0]
        rules = LEVEL_RULES[level]
        fitting = [w for w in THEMES_BY_ID[theme_id]["words"] if len(w) <= rules["size"]]
        words = random.sample(fitting, rules["words"])
        grid, placed = build_grid(words, level, random.Random())
        return WordSearchState(level=level, theme_id=theme_id, grid=grid, words=placed).model_dump()

    def seen_item_ids(self, state: dict[str, Any]) -> list[str]:
        return [state["theme_id"]]

    async def validate_state(self, state: dict[str, Any]) -> dict[str, Any]:
        try:
            return WordSearchState.model_validate(state).model_dump()
        except ValueError as exc:
            raise ValueError("The saved word search is invalid.") from exc

    async def render(self, *, state: dict[str, Any], user_context: dict[str, Any]) -> GameView:
        current = WordSearchState.model_validate(state)
        size = LEVEL_RULES[current.level]["size"]
        found_cells = {i for p in current.words if p.word in current.found for i in p.cells}
        hint_cells = {p.cells[0] for p in current.words if p.word in current.hinted and p.word not in current.found}
        if current.finished:
            # At the end every word is shown, found or not.
            found_cells |= {i for p in current.words for i in p.cells}

        def cell_state(i: int):
            if i == current.first:
                return "selected"
            if i in found_cells:
                return "matched"
            if i in hint_cells:
                return "hint"
            return None

        cells = [
            GameOption(
                id=str(i),
                label=letter,
                description=f"{letter}, row {i // size + 1}, column {i % size + 1}"
                + (", chosen" if i == current.first else ", in a found word" if i in found_cells else ""),
                state=cell_state(i),
                disabled=current.finished,
            )
            for i, letter in enumerate(current.grid)
        ]
        checklist = [
            GameOption(id=p.word, label=p.word.capitalize(), state="matched" if p.word in current.found else None)
            for p in current.words
        ]
        total = len(current.words)
        title = THEMES_BY_ID[current.theme_id]["title"]
        if current.finished:
            found = len(current.found)
            if current.cancelled:
                message = (
                    f"We stopped the word search. You found {found} of {total} words; they are all shown now."
                    if found
                    else "We stopped the word search. The words are all shown now."
                )
            else:
                message = f"You found all {total} words. Thanks for playing!"
            return GameView(
                type="summary",
                title="Word Search",
                message=message,
                feedback=None if current.cancelled else current.feedback,
                feedback_correct=None if current.cancelled else current.feedback_correct,
                options=cells,
                board_columns=size,
                checklist=checklist,
            checklist_note=LEVEL_RULES[current.level]["ways"],
                can_skip=False,
                can_pause=False,
                can_end=False,
                progress_text="Finished",
                perfect_score=not current.cancelled and not current.hinted,
            )
        message = (
            "Now tap the word’s last letter."
            if current.first is not None
            else f"{title}: tap a word’s first letter, then its last."
        )
        return GameView(
            type="board",
            title="Word Search",
            message=message,
            feedback=current.feedback,
            feedback_correct=current.feedback_correct,
            options=cells,
            board_columns=size,
            checklist=checklist,
            checklist_note=LEVEL_RULES[current.level]["ways"],
            can_skip=False,
            can_hint=len(current.found) + len(set(current.hinted) - set(current.found)) < total,
            progress_text=f"Found {len(current.found)} of {total} words",
            progress_done=len(current.found),
            progress_total=total,
        )

    async def handle_action(
        self,
        *,
        state: dict[str, Any],
        action: GameAction,
        user_context: dict[str, Any],
    ) -> dict[str, Any]:
        current = WordSearchState.model_validate(state)
        if current.finished:
            raise ValueError("This word search is already finished.")
        if action.type == "end":
            current.finished = True
            current.cancelled = True
            current.first = None
            current.feedback = None
            current.feedback_correct = None
            return current.model_dump()
        if action.type in {"pause", "resume", "start"}:
            return current.model_dump()
        if action.type == "hint":
            waiting = [p.word for p in current.words if p.word not in current.found and p.word not in current.hinted]
            if not waiting:
                raise ValueError("There are no more hints.")
            word = waiting[0]
            current.hinted.append(word)
            current.feedback = f"{word.capitalize()} starts at the highlighted letter."
            current.feedback_correct = None
            return current.model_dump()
        if action.type != "choose":
            raise ValueError("That action is not supported by this game.")
        try:
            cell = int(action.option_id or "")
        except ValueError as exc:
            raise ValueError("That is not a letter in the grid.") from exc
        if not 0 <= cell < len(current.grid):
            raise ValueError("That is not a letter in the grid.")

        if current.first is None:
            current.first = cell
            current.feedback = None
            current.feedback_correct = None
            return current.model_dump()
        if cell == current.first:
            # The same letter again: changed their mind.
            current.first = None
            current.feedback = "No problem. Tap a word’s first letter when you are ready."
            current.feedback_correct = None
            return current.model_dump()

        size = LEVEL_RULES[current.level]["size"]
        path = _line(current.first, cell, size)
        current.first = None
        if path is None:
            current.feedback = "Those letters are not in a straight line. Try again."
            current.feedback_correct = None
            return current.model_dump()
        match = next(
            (p for p in current.words if p.word not in current.found and (p.cells == path or p.cells == path[::-1])),
            None,
        )
        if match is None:
            word = "".join(current.grid[i] for i in path)
            already = any(p.word in current.found and set(p.cells) == set(path) for p in current.words)
            current.feedback = (
                f"You have already found {word.capitalize()}."
                if already
                else f"{missed_answer(user_context, previous=current.feedback)} That is not one of the words."
            )
            current.feedback_correct = None if already else False
            return current.model_dump()

        current.found.append(match.word)
        current.responses.append({"word": match.word, "correct": True})
        lead = right_answer(user_context, previous=current.feedback, run=run_of_right(current.responses))
        current.feedback = f"{lead} You found {match.word.capitalize()}."
        current.feedback_correct = True
        if len(current.found) == len(current.words):
            current.finished = True
        return current.model_dump()
