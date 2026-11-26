"""Today's puzzle: three quick questions, the same for everyone on a given
day and new the next, a reason to come back with no streak to lose.

Each day borrows one of the other games, in turn (a quiz, a pattern, an odd
one out, a word, a sum), and that game plays its three items for the day:
its own screens, reactions and checks, unchanged."""

import random
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any

from pydantic import BaseModel, ValidationError

from ...core.base import GamePlugin
from ...core.models import GameAction, GameDefinition, GameView
from ..everyday_maths import game as maths
from ..odd_one_out import game as odd
from ..trivia import game as trivia
from ..what_comes_next import game as patterns
from ..word_unscramble import game as words

ITEMS_A_DAY = 3
TITLE = "Today’s puzzle"


class _Kind:
    def __init__(self, plugin: GamePlugin, pool, count_key: str, noun: str, extra: dict | None = None):
        self.plugin = plugin
        self._pool = pool
        self.count_key = count_key
        self.noun = noun
        self.extra = extra or {}

    def pool(self) -> list[str]:
        return sorted(self._pool())


# The day's game, in this order, one a day. Easy levels only: a daily
# puzzle should be a pleasant minute, not a test.
KINDS: dict[str, _Kind] = {
    "friendly_trivia": _Kind(trivia.TriviaGame(), lambda: trivia.QUESTIONS_BY_ID, "question_count", "a quiz"),
    "what_comes_next": _Kind(
        patterns.WhatComesNextGame(),
        lambda: [p["id"] for p in patterns.PUZZLES if p["level"] == "gentle"],
        "puzzle_count",
        "patterns",
        {"level": "gentle"},
    ),
    "odd_one_out": _Kind(
        odd.OddOneOutGame(),
        lambda: [r["id"] for r in odd.ROUNDS if r["level"] == "easy"],
        "round_count",
        "odd ones out",
        {"level": "easy"},
    ),
    "word_unscramble": _Kind(words.WordUnscrambleGame(), lambda: words.WORDS_BY_ID, "word_count", "words"),
    "everyday_maths": _Kind(
        maths.EverydayMathsGame(),
        lambda: [q["id"] for q in maths.ACTIVE if q["level"] == "gentle"],
        "question_count",
        "everyday sums",
        {"level": "gentle"},
    ),
}
ORDER = list(KINDS)


def kind_for(day: date) -> str:
    return ORDER[day.toordinal() % len(ORDER)]


def items_for(day: date) -> list[str]:
    """The day's items: the same for everyone, whatever the time of asking."""
    pool = KINDS[kind_for(day)].pool()
    return random.Random(f"daily-puzzle:{day.isoformat()}").sample(pool, ITEMS_A_DAY)


def _today(preferences: dict[str, Any]) -> date:
    """The player's own date (sent by the app, so the puzzle changes at their
    midnight), trusted only within a day of the server's."""
    server = datetime.now(UTC).date()
    sent = preferences.get("date")
    if sent is None:
        return server
    try:
        day = date.fromisoformat(str(sent))
    except ValueError as exc:
        raise ValueError("date must be YYYY-MM-DD.") from exc
    if abs(day - server) > timedelta(days=1):
        raise ValueError("date is too far from today.")
    return day


class DailyPuzzleState(BaseModel):
    day: str
    game: str
    inner: dict[str, Any]


class DailyPuzzleGame(GamePlugin):
    @property
    def definition(self) -> GameDefinition:
        return GameDefinition(
            id="daily_puzzle",
            version=1,
            title=TITLE,
            description="Three quick puzzles, new every day.",
            instructions=(
                "A new puzzle every day, the same for everyone: three quick "
                "questions from one of the games. Come back tomorrow for the next one."
            ),
            estimated_minutes=2,
            supports=["routine", "reasoning", "language"],
            icon_url=f"{trivia.MEDIA_BASE_URL}/games/daily-puzzle/icon.svg",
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
        day = _today(preferences)
        game_id = kind_for(day)
        kind = KINDS[game_id]
        chosen = items_for(day)
        # The game picks unseen items first: everything else counts as seen,
        # so it takes exactly the day's three.
        others = [item for item in kind.pool() if item not in chosen]
        inner = await kind.plugin.create_initial_state(
            user_id=user_id,
            preferences={kind.count_key: ITEMS_A_DAY, **kind.extra},
            recently_seen=others,
        )
        return DailyPuzzleState(day=day.isoformat(), game=game_id, inner=inner).model_dump()

    async def validate_state(self, state: dict[str, Any]) -> dict[str, Any]:
        try:
            current = DailyPuzzleState.model_validate(state)
            date.fromisoformat(current.day)
        except (ValidationError, ValueError) as exc:
            raise ValueError("The saved daily puzzle is invalid.") from exc
        if current.game not in KINDS:
            raise ValueError("The saved daily puzzle is invalid.")
        current.inner = await KINDS[current.game].plugin.validate_state(current.inner)
        return current.model_dump()

    async def is_complete(self, state: dict[str, Any]) -> bool:
        current = DailyPuzzleState.model_validate(state)
        return await KINDS[current.game].plugin.is_complete(current.inner)

    async def is_low_risk_text(self, *, state: dict[str, Any], text: str) -> bool:
        current = DailyPuzzleState.model_validate(state)
        return await KINDS[current.game].plugin.is_low_risk_text(state=current.inner, text=text)

    async def render(self, *, state: dict[str, Any], user_context: dict[str, Any]) -> GameView:
        current = DailyPuzzleState.model_validate(state)
        view = await KINDS[current.game].plugin.render(state=current.inner, user_context=user_context)
        view.title = TITLE
        if view.type == "summary":
            view.message = f"{view.message} Come back tomorrow for a new puzzle."
        return view

    async def handle_action(
        self,
        *,
        state: dict[str, Any],
        action: GameAction,
        user_context: dict[str, Any],
    ) -> dict[str, Any]:
        current = DailyPuzzleState.model_validate(state)
        current.inner = await KINDS[current.game].plugin.handle_action(
            state=current.inner, action=action, user_context=user_context
        )
        return current.model_dump()
