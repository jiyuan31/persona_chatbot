"""Noughts and crosses against the assistant: rules everyone knows, and a
friendly opponent. The player is X; the player and the assistant take turns
to go first, game by game. The assistant plays by simple rules with some
chance in them, never perfectly: Relaxed is an easy game, Thoughtful a fair
one. With the player always first and a fixed opening, Thoughtful drew
about six games in ten; the settings below are tuned by simulation against a
typical player (takes wins, always blocks, likes the centre), with turns
taken to go first: Relaxed about 75% won, 21% drawn, 4% lost; Thoughtful
about 46% won, 42% drawn, 12% lost."""

import os
import random
from collections.abc import Sequence
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from ...core.base import GamePlugin
from ...core.models import GameAction, GameDefinition, GameLevel, GameOption, GameView
from ...core.reactions import style_of

MEDIA_BASE_URL = os.getenv("MEDIA_BASE_URL", "http://localhost:8000/media").rstrip("/")
ICON_URL = f"{MEDIA_BASE_URL}/games/noughts-crosses/icon.svg"

PLAYER, ASSISTANT, EMPTY = "X", "O", ""
LINES = (
    (0, 1, 2), (3, 4, 5), (6, 7, 8),
    (0, 3, 6), (1, 4, 7), (2, 5, 8),
    (0, 4, 8), (2, 4, 6),
)
PLACES = (
    "the top left", "the top middle", "the top right",
    "the middle left", "the centre", "the middle right",
    "the bottom left", "the bottom middle", "the bottom right",
)
LEVELS = ("relaxed", "thoughtful")
# How likely each level is to take a win it can see, to block the player's,
# and (otherwise) to prefer the centre and corners over any square.
# fork: how likely to set up two threes-in-waiting at once (a player who
# always blocks can only lose that way, so without it Thoughtful mostly drew).
STYLE = {
    "relaxed": {"win": 0.6, "block": 0.3, "fork": 0.0, "good_square": 0.3},
    "thoughtful": {"win": 1.0, "block": 0.65, "fork": 1.0, "good_square": 0.7},
}

# The end of a game, in the assistant's speaking style. Calm has no "!".
ENDINGS = {
    "win": {
        "calm_gentle": "You won, with three in a row. Well played.",
        "cheerful_encouraging": "You won, three in a row! Well played!",
        "clear_practical": "You won: three in a row.",
    },
    "loss": {
        "calm_gentle": "I got three in a row this time. Shall we play again?",
        "cheerful_encouraging": "I got three in a row this time! Fancy another game?",
        "clear_practical": "I got three in a row this time.",
    },
    "draw": {
        "calm_gentle": "It’s a draw. Nobody got three in a row.",
        "cheerful_encouraging": "It’s a draw! A close game.",
        "clear_practical": "It’s a draw.",
    },
}


def winner(board: Sequence[str]) -> tuple[str, tuple[int, int, int]] | None:
    for line in LINES:
        a, b, c = (board[i] for i in line)
        if a and a == b == c:
            return a, line
    return None


def _completing(board: Sequence[str], mark: str) -> list[int]:
    """Squares that would give ``mark`` three in a row."""
    found = []
    for line in LINES:
        marks = [board[i] for i in line]
        if marks.count(mark) == 2 and marks.count(EMPTY) == 1:
            found.append(line[marks.index(EMPTY)])
    return found


def _with(board: Sequence[str], square: int, mark: str) -> list[str]:
    after = list(board)
    after[square] = mark
    return after


def assistant_move(board: Sequence[str], level: str, rng: random.Random = random) -> int:
    settings = STYLE[level]
    empty = [i for i, mark in enumerate(board) if mark == EMPTY]
    wins = _completing(board, ASSISTANT)
    if wins and rng.random() < settings["win"]:
        return rng.choice(wins)
    blocks = _completing(board, PLAYER)
    if blocks and rng.random() < settings["block"]:
        return rng.choice(blocks)
    if not blocks and rng.random() < settings["fork"]:
        forks = [i for i in empty if len(_completing(_with(board, i, ASSISTANT), ASSISTANT)) >= 2]
        if forks:
            return rng.choice(forks)
    # Otherwise the centre or a corner, or now and then any square, so no
    # two games follow the same path.
    good = [i for i in (4, 0, 2, 6, 8) if board[i] == EMPTY]
    if good and rng.random() < settings["good_square"]:
        return rng.choice(good)
    return rng.choice(empty)


class NoughtsCrossesState(BaseModel):
    level: Literal["relaxed", "thoughtful"] = "relaxed"
    # Who went first: games saved before turn-taking were the player's.
    starter: Literal["X", "O"] = PLAYER
    board: list[str] = Field(default_factory=lambda: [EMPTY] * 9)
    result: Literal["win", "loss", "draw"] | None = None
    line: list[int] = Field(default_factory=list)
    feedback: str | None = None
    finished: bool = False
    cancelled: bool = False

    @model_validator(mode="after")
    def validate_board(self):
        if len(self.board) != 9 or any(mark not in (PLAYER, ASSISTANT, EMPTY) for mark in self.board):
            raise ValueError("The board is invalid.")
        # Whoever went first is never behind and at most one mark ahead.
        second = ASSISTANT if self.starter == PLAYER else PLAYER
        if self.board.count(self.starter) - self.board.count(second) not in (0, 1):
            raise ValueError("The board is invalid.")
        return self


class NoughtsCrossesGame(GamePlugin):
    @property
    def definition(self) -> GameDefinition:
        return GameDefinition(
            id="noughts_crosses",
            version=1,
            title="Noughts and Crosses",
            description="A friendly game against me.",
            instructions=(
                "You are X and I am O. We take turns to put a mark in an empty "
                "square; three in a row, across, down or corner to corner, wins. "
                "We take it in turns to go first, game by game."
            ),
            estimated_minutes=2,
            supports=["strategy", "attention", "social"],
            icon_url=ICON_URL,
            uses_gemini=False,
            requires_images=False,
            maximum_players=1,
            levels=[
                GameLevel(
                    id="relaxed",
                    label="Relaxed",
                    description="An easy game: I often miss things.",
                    preferences={"level": "relaxed"},
                ),
                GameLevel(
                    id="thoughtful",
                    label="Thoughtful",
                    description="A fair game: I try to win, but I do slip up.",
                    preferences={"level": "thoughtful"},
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
        level = preferences.get("level", "relaxed")
        if level not in LEVELS:
            raise ValueError(f"level must be one of {', '.join(LEVELS)}.")
        # Take turns: whoever did not go first last time goes first now.
        last = next((item for item in recently_seen if item.startswith("first:")), None)
        # The very first game is the player's.
        starter = ASSISTANT if last == f"first:{PLAYER}" else PLAYER
        state = NoughtsCrossesState(level=level, starter=starter)
        if starter == ASSISTANT:
            opening = assistant_move(state.board, level)
            state.board[opening] = ASSISTANT
            state.feedback = f"I’ll go first this time. I put my O in {PLACES[opening]}."
        else:
            state.feedback = "You go first this time."
        return state.model_dump()

    def seen_item_ids(self, state: dict[str, Any]) -> list[str]:
        # Who went first, so the next game can be the other's turn.
        return [f"first:{state.get('starter', PLAYER)}"]

    async def validate_state(self, state: dict[str, Any]) -> dict[str, Any]:
        try:
            return NoughtsCrossesState.model_validate(state).model_dump()
        except ValueError as exc:
            raise ValueError("The saved noughts and crosses game is invalid.") from exc

    async def render(self, *, state: dict[str, Any], user_context: dict[str, Any]) -> GameView:
        current = NoughtsCrossesState.model_validate(state)
        cells = [
            GameOption(
                id=str(i),
                label=mark,
                # Read out where it is and what is there.
                description=f"{PLACES[i][4:].capitalize()}: "
                + ("your X" if mark == PLAYER else "my O" if mark == ASSISTANT else "empty"),
                state="matched" if i in current.line else None,
                disabled=bool(mark) or current.finished,
            )
            for i, mark in enumerate(current.board)
        ]
        if current.finished:
            if current.cancelled:
                message = "We stopped the game. You can play again any time."
            else:
                message = current.feedback or "Thanks for playing!"
            return GameView(
                type="summary",
                title="Noughts and Crosses",
                message=message,
                options=cells,
                board_columns=3,
                can_skip=False,
                can_pause=False,
                can_end=False,
                progress_text="Finished",
                perfect_score=current.result == "win",
            )
        return GameView(
            type="board",
            title="Noughts and Crosses",
            message="Your turn: tap an empty square.",
            feedback=current.feedback,
            options=cells,
            board_columns=3,
            can_skip=False,
            progress_text="You are X, I am O",
        )

    async def handle_action(
        self,
        *,
        state: dict[str, Any],
        action: GameAction,
        user_context: dict[str, Any],
    ) -> dict[str, Any]:
        current = NoughtsCrossesState.model_validate(state)
        if current.finished:
            raise ValueError("This game is already finished.")
        if action.type == "end":
            current.finished = True
            current.cancelled = True
            current.feedback = None
            return current.model_dump()
        if action.type in {"pause", "resume", "start"}:
            return current.model_dump()
        if action.type != "choose":
            raise ValueError("That action is not supported by this game.")
        try:
            square = int(action.option_id or "")
        except ValueError as exc:
            raise ValueError("That is not a square on the board.") from exc
        if not 0 <= square < 9:
            raise ValueError("That is not a square on the board.")
        if current.board[square]:
            raise ValueError("That square is already taken.")

        style = style_of(user_context)
        current.board[square] = PLAYER
        if self._settle(current, style):
            return current.model_dump()
        reply = assistant_move(current.board, current.level)
        current.board[reply] = ASSISTANT
        if not self._settle(current, style):
            current.feedback = f"I put my O in {PLACES[reply]}."
        else:
            current.feedback = f"I put my O in {PLACES[reply]}. {current.feedback}"
        return current.model_dump()

    @staticmethod
    def _settle(state: NoughtsCrossesState, style: str) -> bool:
        """Finish the game if someone has won or the board is full."""
        won = winner(state.board)
        if won:
            mark, line = won
            state.result = "win" if mark == PLAYER else "loss"
            state.line = list(line)
        elif all(state.board):
            state.result = "draw"
        else:
            return False
        state.finished = True
        state.feedback = ENDINGS[state.result][style]
        return True
