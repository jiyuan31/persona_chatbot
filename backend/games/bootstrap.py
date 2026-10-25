from .core.registry import game_registry
from .plugins.odd_one_out.game import OddOneOutGame
from .plugins.picture_matching.game import PictureMatchingGame
from .plugins.trivia.game import TriviaGame


def register_games() -> None:
    if not game_registry.contains("friendly_trivia"):
        game_registry.register(TriviaGame())
    if not game_registry.contains("picture_matching"):
        game_registry.register(PictureMatchingGame())
    if not game_registry.contains("odd_one_out"):
        game_registry.register(OddOneOutGame())