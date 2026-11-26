from .core.registry import game_registry
from .plugins.daily_puzzle.game import DailyPuzzleGame
from .plugins.noughts_crosses.game import NoughtsCrossesGame
from .plugins.word_search.game import WordSearchGame
from .plugins.everyday_maths.game import EverydayMathsGame
from .plugins.memory_lane.game import MemoryLaneGame
from .plugins.my_garden.game import MyGardenGame
from .plugins.odd_one_out.game import OddOneOutGame
from .plugins.picture_matching.game import PictureMatchingGame
from .plugins.sort_it_out.game import SortItOutGame
from .plugins.trivia.game import TriviaGame
from .plugins.what_comes_next.game import WhatComesNextGame
from .plugins.word_unscramble.game import WordUnscrambleGame


def register_games() -> None:
    if not game_registry.contains("friendly_trivia"):
        game_registry.register(TriviaGame())
    if not game_registry.contains("picture_matching"):
        game_registry.register(PictureMatchingGame())
    if not game_registry.contains("odd_one_out"):
        game_registry.register(OddOneOutGame())
    if not game_registry.contains("word_unscramble"):
        game_registry.register(WordUnscrambleGame())
    if not game_registry.contains("everyday_maths"):
        game_registry.register(EverydayMathsGame())
    if not game_registry.contains("memory_lane"):
        game_registry.register(MemoryLaneGame())
    if not game_registry.contains("what_comes_next"):
        game_registry.register(WhatComesNextGame())
    if not game_registry.contains("sort_it_out"):
        game_registry.register(SortItOutGame())
    if not game_registry.contains("noughts_crosses"):
        game_registry.register(NoughtsCrossesGame())
    if not game_registry.contains("word_search"):
        game_registry.register(WordSearchGame())
    if not game_registry.contains("daily_puzzle"):
        game_registry.register(DailyPuzzleGame())
    if not game_registry.contains("my_garden"):
        game_registry.register(MyGardenGame())