from .base import GamePlugin


class GameRegistry:
    def __init__(self) -> None:
        self._games: dict[str, GamePlugin] = {}

    def register(self, game: GamePlugin) -> None:
        game_id = game.definition.id
        if game_id in self._games:
            raise ValueError(f"Game '{game_id}' is already registered.")
        self._games[game_id] = game

    def unregister(self, game_id: str) -> None:
        self._games.pop(game_id, None)

    def get(self, game_id: str) -> GamePlugin:
        game = self._games.get(game_id)
        if game is None:
            raise KeyError(f"Game '{game_id}' was not found.")
        return game

    def list_enabled(self) -> list[GamePlugin]:
        return [
            game
            for game in self._games.values()
            if game.definition.enabled
        ]

    def contains(self, game_id: str) -> bool:
        return game_id in self._games


game_registry = GameRegistry()