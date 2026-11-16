from abc import ABC, abstractmethod
from collections.abc import Sequence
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