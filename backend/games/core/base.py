from abc import ABC, abstractmethod
from collections.abc import Sequence
from datetime import date
from typing import Any

from .models import GameAction, GameDefinition, GameView


class GamePlugin(ABC):
    @property
    @abstractmethod
    def definition(self) -> GameDefinition:
        raise NotImplementedError

    @abstractmethod
    async def create_initial_state(
        self,
        *,
        user_id: str,
        preferences: dict[str, Any],
        recently_seen: Sequence[str] = (),
    ) -> dict[str, Any]:
        """``recently_seen``: item ids this player's latest games of this kind
        showed, most recent first (from ``seen_item_ids``), so a game can pick
        new ones first (``variety.pick_fresh``)."""
        raise NotImplementedError

    # The lists a game's items are kept in, whichever the game uses.
    _ITEM_LISTS = ("question_ids", "round_ids", "word_ids", "puzzle_ids", "item_ids")

    def score(self, state: dict[str, Any]) -> tuple[int, int] | None:
        """(right, out of) for a game played to the end, for personal bests.
        None for a game stopped early or one without a score (Memory Lane,
        a board game). Games that keep ``responses`` marked ``correct`` or
        ``solved`` and a list of their items are scored without more code."""
        if not state.get("finished") or state.get("cancelled"):
            return None
        responses = state.get("responses")
        items = next((state[key] for key in self._ITEM_LISTS if isinstance(state.get(key), list)), None)
        if not isinstance(responses, list) or not items:
            return None
        right = sum(1 for r in responses if isinstance(r, dict) and (r.get("correct") or r.get("solved")))
        return right, len(items)

    def best_key(self, state: dict[str, Any]) -> str:
        """Which best a score counts towards: its level or topic (an Easy
        score is not compared with a Harder one). "" for a game without levels."""
        return str(state.get("level") or state.get("topic") or "")

    def seen_item_ids(self, state: dict[str, Any]) -> list[str]:
        """The items (questions, words, pictures) a saved game showed, for
        ``recently_seen``. Default none: the game does not avoid repeats."""
        return []

    @abstractmethod
    async def render(
        self,
        *,
        state: dict[str, Any],
        user_context: dict[str, Any],
    ) -> GameView:
        raise NotImplementedError

    @abstractmethod
    async def handle_action(
        self,
        *,
        state: dict[str, Any],
        action: GameAction,
        user_context: dict[str, Any],
    ) -> dict[str, Any]:
        raise NotImplementedError

    async def refresh_state(
        self, state: dict[str, Any], *, today: date, hour: int | None = None
    ) -> dict[str, Any]:
        """An ongoing game catching up on the days since it was last opened
        (GameDefinition.ongoing). Nothing runs while the app is closed: time
        is worked out here, from the saved last day and ``today`` (the
        player's own date); ``hour`` is the hour on their clock, for words
        that depend on it ("Good evening"), None when not known. Default:
        nothing changes with time."""
        return state

    async def validate_state(self, state: dict[str, Any]) -> dict[str, Any]:
        return state

    async def migrate_state(
        self,
        *,
        state: dict[str, Any],
        from_version: int,
    ) -> dict[str, Any]:
        return state

    async def is_complete(self, state: dict[str, Any]) -> bool:
        return state.get("finished") is True

    async def is_low_risk_text(self, *, state: dict[str, Any], text: str) -> bool:
        """Whether typed text is so constrained it needs only the safety rules.

        True lets the server skip the slow model classifier for this answer
        (the keyword rules still run). Default False: every typed answer gets
        the full check. Only return True for text that cannot express
        anything beyond an attempt at the expected answer.
        """
        return False