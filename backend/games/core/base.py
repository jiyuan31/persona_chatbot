from abc import ABC, abstractmethod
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
    ) -> dict[str, Any]:
        raise NotImplementedError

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