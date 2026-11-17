import asyncio
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.database.base import Base
from backend.database.models import Conversation, User
from backend.games.core.models import GameAction
from backend.games.core.models import GameActionRequest, StartGameRequest
from backend.games.core.registry import GameRegistry
from backend.games.core.repository import GameSessionRepository
from backend.games.core.service import GameService
from backend.games.plugins.picture_matching.game import PictureMatchingGame
from backend.games.plugins.trivia.game import TriviaGame
from backend.safety.models import SafetyAssessment, SafetyCategory, SafetyLevel
from frontend.chainlit_app import normalize_game_command
from frontend.game_renderer import render_game_view


@pytest.mark.parametrize(
    "content",
    [
        "play games",
        "Play Games!",
        "/play games",
        "  play   games  ",
    ],
)
def test_game_command_normalization(content):
    assert normalize_game_command(content) == "play games"


def test_trivia_game_contract_and_action_validation():
    async def run():
        game = TriviaGame()
        state = await game.create_initial_state(
            user_id="user",
            preferences={"question_count": 2},
        )
        state = await game.validate_state(state)
        view = await game.render(state=state, user_context={})
        assert view.type == "choice"
        assert view.options

        with pytest.raises(ValueError):
            await game.handle_action(
                state=state,
                action=GameAction(type="choose", option_id="invalid"),
                user_context={},
            )

        state = await game.handle_action(
            state=state,
            action=GameAction(type="skip"),
            user_context={},
        )
        assert state["current_index"] == 1

        state = await game.handle_action(
            state=state,
            action=GameAction(type="end"),
            user_context={},
        )
        assert await game.is_complete(state)
        final_view = await game.render(state=state, user_context={})
        assert final_view.type == "summary"

    asyncio.run(run())


def test_picture_matching_game_contract_and_actions():
    async def run():
        game = PictureMatchingGame()
        state = await game.create_initial_state(
            user_id="user",
            preferences={"number_of_pairs": 2},
        )
        state = await game.validate_state(state)
        view = await game.render(state=state, user_context={})
        assert view.type == "card_grid"
        assert len(view.options) == 4
        assert all(option.image_url for option in view.options)

        first_card = state["cards"][0]
        different_card = next(
            card
            for card in state["cards"]
            if card["pair_id"] != first_card["pair_id"]
        )
        state = await game.handle_action(
            state=state,
            action=GameAction(type="choose", option_id=first_card["id"]),
            user_context={},
        )
        state = await game.handle_action(
            state=state,
            action=GameAction(type="choose", option_id=different_card["id"]),
            user_context={},
        )
        assert state["phase"] == "showing_mismatch"
        assert state["turns"] == 1
        mismatch_view = await game.render(state=state, user_context={})
        # No Continue button: the mismatched cards stay up and stay choosable.
        assert all(option.id != "continue" for option in mismatch_view.options)
        assert len(mismatch_view.options) == 4
        shown = [o for o in mismatch_view.options if o.description.startswith("Not a match.")]
        assert {o.id for o in shown} == {first_card["id"], different_card["id"]}

        # Sessions saved while Continue existed can still use it.
        legacy = await game.handle_action(
            state=state,
            action=GameAction(type="choose", option_id="continue"),
            user_context={},
        )
        assert legacy["selected_card_ids"] == [] and legacy["phase"] == "playing"

        matching_card = next(
            card
            for card in state["cards"]
            if (
                card["pair_id"] == first_card["pair_id"]
                and card["id"] != first_card["id"]
            )
        )
        # The next pick turns the mismatch over and starts a new turn with that card,
        # even when it is one of the two cards that were just shown.
        state = await game.handle_action(
            state=state,
            action=GameAction(type="choose", option_id=first_card["id"]),
            user_context={},
        )
        assert state["phase"] == "playing"
        assert state["selected_card_ids"] == [first_card["id"]]
        state = await game.handle_action(
            state=state,
            action=GameAction(type="choose", option_id=matching_card["id"]),
            user_context={},
        )
        assert set(state["matched_card_ids"]) == {
            first_card["id"],
            matching_card["id"],
        }
        assert state["turns"] == 2

        with pytest.raises(ValueError):
            await game.create_initial_state(
                user_id="user",
                preferences={"number_of_pairs": True},
            )

    asyncio.run(run())


def test_odd_one_out_content_is_consistent():
    from pathlib import Path

    from backend.games.plugins.odd_one_out.game import ROUNDS

    media_games = Path(__file__).resolve().parents[1] / "media" / "games"
    assert len({round_["id"] for round_ in ROUNDS}) == len(ROUNDS)
    for round_ in ROUNDS:
        item_ids = [item["id"] for item in round_["items"]]
        assert len(item_ids) == 4 and len(set(item_ids)) == 4
        assert round_["answer"] in item_ids
        assert round_["explanation"]
        # Every item has a picture, and the file is really there.
        for item in round_["items"]:
            assert item.get("image"), f"{round_['id']}/{item['id']} has no picture"
            assert (media_games / item["image"]).is_file(), item["image"]


def test_odd_one_out_game_contract_and_actions():
    from backend.games.plugins.odd_one_out.game import ROUNDS_BY_ID, OddOneOutGame

    async def run():
        game = OddOneOutGame()
        state = await game.create_initial_state(
            user_id="user",
            preferences={"round_count": 3},
        )
        state = await game.validate_state(state)
        view = await game.render(state=state, user_context={})
        assert view.type == "image_choice"
        assert len(view.options) == 4
        assert all(option.image_url and option.label for option in view.options)
        assert view.progress_text == "Round 1 of 3"

        with pytest.raises(ValueError):
            await game.handle_action(
                state=state,
                action=GameAction(type="choose", option_id="invalid"),
                user_context={},
            )

        answer = ROUNDS_BY_ID[state["round_ids"][0]]["answer"]
        state = await game.handle_action(
            state=state,
            action=GameAction(type="choose", option_id=answer),
            user_context={},
        )
        assert state["responses"][0]["correct"] is True
        assert state["feedback"].startswith("That’s right!")

        wrong = next(
            item["id"]
            for item in ROUNDS_BY_ID[state["round_ids"][1]]["items"]
            if item["id"] != ROUNDS_BY_ID[state["round_ids"][1]]["answer"]
        )
        state = await game.handle_action(
            state=state,
            action=GameAction(type="choose", option_id=wrong),
            user_context={},
        )
        assert state["responses"][1]["correct"] is False
        assert state["feedback"].startswith("Good try.")

        state = await game.handle_action(
            state=state,
            action=GameAction(type="skip"),
            user_context={},
        )
        assert await game.is_complete(state)
        summary = await game.render(state=state, user_context={})
        assert summary.type == "summary"
        assert "1 of 3" in summary.message

        with pytest.raises(ValueError):
            await game.create_initial_state(
                user_id="user",
                preferences={"round_count": 0},
            )

        # A tampered saved state is rejected rather than rendered.
        broken = dict(state, item_orders=[["x"]] * 3)
        with pytest.raises(ValueError):
            await game.validate_state(broken)

    asyncio.run(run())


def test_perfect_score_is_flagged_only_for_flawless_finished_games():
    from backend.games.plugins.odd_one_out.game import ROUNDS_BY_ID, OddOneOutGame
    from backend.games.plugins.trivia.game import QUESTIONS_BY_ID

    async def play(game, state, pick):
        while not await game.is_complete(state):
            view = await game.render(state=state, user_context={})
            assert view.perfect_score is False  # never while playing
            state = await game.handle_action(
                state=state, action=pick(state), user_context={}
            )
        return await game.render(state=state, user_context={})

    async def run():
        # Quiz: all right → perfect; one wrong → not.
        quiz = TriviaGame()
        right = lambda s: GameAction(  # noqa: E731
            type="choose",
            option_id=QUESTIONS_BY_ID[s["question_ids"][s["current_index"]]]["answer"],
        )
        state = await quiz.create_initial_state(user_id="u", preferences={"question_count": 3})
        assert (await play(quiz, state, right)).perfect_score is True

        def wrong_first(s):
            question = QUESTIONS_BY_ID[s["question_ids"][s["current_index"]]]
            if s["current_index"] == 0:
                return GameAction(
                    type="choose",
                    option_id=next(o["id"] for o in question["options"] if o["id"] != question["answer"]),
                )
            return GameAction(type="choose", option_id=question["answer"])

        state = await quiz.create_initial_state(user_id="u", preferences={"question_count": 3})
        assert (await play(quiz, state, wrong_first)).perfect_score is False

        # Odd One Out: all right → perfect; a skip → not; stopping early → not.
        odd = OddOneOutGame()
        spot = lambda s: GameAction(  # noqa: E731
            type="choose",
            option_id=ROUNDS_BY_ID[s["round_ids"][s["current_index"]]]["answer"],
        )
        state = await odd.create_initial_state(user_id="u", preferences={"round_count": 3})
        assert (await play(odd, state, spot)).perfect_score is True

        state = await odd.create_initial_state(user_id="u", preferences={"round_count": 3})
        skip_last = lambda s: GameAction(type="skip") if s["current_index"] == 2 else spot(s)  # noqa: E731
        assert (await play(odd, state, skip_last)).perfect_score is False

        state = await odd.create_initial_state(user_id="u", preferences={"round_count": 3})
        state = await odd.handle_action(state=state, action=spot(state), user_context={})
        state = await odd.handle_action(state=state, action=GameAction(type="end"), user_context={})
        assert (await odd.render(state=state, user_context={})).perfect_score is False

        # Picture Matching: no mismatches → perfect; one mismatch → not.
        matching = PictureMatchingGame()

        def flawless(s):
            if s["selected_card_ids"]:
                first = next(c for c in s["cards"] if c["id"] == s["selected_card_ids"][0])
                twin = next(c for c in s["cards"] if c["pair_id"] == first["pair_id"] and c["id"] != first["id"])
                return GameAction(type="choose", option_id=twin["id"])
            card = next(c for c in s["cards"] if c["id"] not in s["matched_card_ids"])
            return GameAction(type="choose", option_id=card["id"])

        state = await matching.create_initial_state(user_id="u", preferences={"number_of_pairs": 3})
        assert (await play(matching, state, flawless)).perfect_score is True

        state = await matching.create_initial_state(user_id="u", preferences={"number_of_pairs": 3})
        first, other = state["cards"][0], next(c for c in state["cards"] if c["pair_id"] != state["cards"][0]["pair_id"])
        for card in (first, other):  # one deliberate mismatch
            state = await matching.handle_action(
                state=state, action=GameAction(type="choose", option_id=card["id"]), user_context={}
            )
        assert (await play(matching, state, flawless)).perfect_score is False

    asyncio.run(run())


def test_quiz_default_length_matches_its_time_estimate():
    from backend.games.plugins.trivia.game import DEFAULT_QUESTION_COUNT, QUESTIONS

    async def run():
        game = TriviaGame()
        state = await game.create_initial_state(user_id="u", preferences={})
        assert len(state["question_ids"]) == DEFAULT_QUESTION_COUNT == 5
        assert DEFAULT_QUESTION_COUNT <= len(QUESTIONS)
        view = await game.render(state=state, user_context={})
        assert view.progress_text == "Question 1 of 5"
        # Roughly 30–60 seconds per question.
        minutes = game.definition.estimated_minutes
        assert DEFAULT_QUESTION_COUNT * 0.5 <= minutes <= DEFAULT_QUESTION_COUNT * 1.0

    asyncio.run(run())


def test_word_unscramble_content_is_consistent():
    from backend.games.plugins.word_unscramble.game import WORDS

    assert len({entry["id"] for entry in WORDS}) == len(WORDS)
    for entry in WORDS:
        assert entry["word"].isalpha() and entry["word"].isupper()
        assert 4 <= len(entry["word"]) <= 8
        assert entry["clue"]


def test_word_unscramble_game_contract_and_actions():
    from backend.games.plugins.word_unscramble.game import (
        MAX_ATTEMPTS,
        MAX_HINTS,
        WORDS_BY_ID,
        WordUnscrambleGame,
    )

    def word(state):
        return WORDS_BY_ID[state["word_ids"][state["current_index"]]]["word"]

    async def act(game, state, **action):
        return await game.handle_action(state=state, action=GameAction(**action), user_context={})

    async def run():
        game = WordUnscrambleGame()
        state = await game.create_initial_state(user_id="u", preferences={"word_count": 4})
        state = await game.validate_state(state)
        view = await game.render(state=state, user_context={})
        assert view.type == "text_input"
        assert view.can_hint is True
        assert view.progress_text == "Word 1 of 4"
        letters = "".join(option.label for option in view.options)
        assert sorted(letters) == sorted(word(state)) and letters != word(state)

        # Word 1: hints reveal the start, up to MAX_HINTS.
        for n in range(1, MAX_HINTS + 1):
            state = await act(game, state, type="hint")
            hinted = await game.render(state=state, user_context={})
            assert " ".join(word(state)[:n]) in hinted.message
        assert (await game.render(state=state, user_context={})).can_hint is False
        with pytest.raises(ValueError):
            await act(game, state, type="hint")
        # Answers are case- and space-insensitive.
        state = await act(game, state, type="submit_text", text=f"  {word(state).lower()} ")
        assert state["current_index"] == 1 and state["responses"][0]["solved"] is True
        assert state["hints_used"] == 0  # reset for the next word

        # Word 2: wrong answers until the word is shown.
        answer = word(state)
        for attempt in range(1, MAX_ATTEMPTS):
            state = await act(game, state, type="submit_text", text="nope")
            assert state["current_index"] == 1 and state["feedback"] == "Not quite. Have another go."
        state = await act(game, state, type="submit_text", text="nope")
        assert state["current_index"] == 2 and answer in state["feedback"]
        assert state["responses"][1]["solved"] is False

        # Word 3: skip shows the answer.
        answer = word(state)
        state = await act(game, state, type="skip")
        assert answer in state["feedback"] and state["responses"][2]["solved"] is False

        # Word 4: solve; game ends, 2 of 4, not perfect.
        state = await act(game, state, type="submit_text", text=word(state))
        assert await game.is_complete(state)
        summary = await game.render(state=state, user_context={})
        assert summary.type == "summary" and "2 of 4" in summary.message
        assert summary.perfect_score is False

        # Perfect only when every word is solved without hints.
        state = await game.create_initial_state(user_id="u", preferences={"word_count": 2})
        state = await act(game, state, type="submit_text", text=word(state))
        state = await act(game, state, type="submit_text", text="wrong")  # a wrong try is fine
        state = await act(game, state, type="submit_text", text=word(state))
        assert (await game.render(state=state, user_context={})).perfect_score is True

        state = await game.create_initial_state(user_id="u", preferences={"word_count": 1})
        state = await act(game, state, type="hint")
        state = await act(game, state, type="submit_text", text=word(state))
        assert (await game.render(state=state, user_context={})).perfect_score is False

        with pytest.raises(ValueError):
            await game.create_initial_state(user_id="u", preferences={"word_count": 0})
        tampered = dict(state, scrambles=["ZZZZZ"])
        with pytest.raises(ValueError):
            await game.validate_state(tampered)

    asyncio.run(run())


@pytest.mark.parametrize(
    ("typed", "close"),
    [
        ("pencil", True),  # right
        ("PENCIL", True),
        ("  pencil ", True),
        ("pencli", True),  # rearranged tiles, wrong order
        ("pencal", True),  # one wrong letter (not one of the tiles)
        ("pensil", True),
        ("pencill", True),  # one extra letter
        ("pncl", True),  # two missing
        ("pxncxx", False),  # three changes: not close any more
        ("help", False),
        ("pencil please", False),  # more than one word
        ("I feel dizzy", False),
        ("pencil!", False),  # punctuation
        ("", False),
    ],
)
def test_word_unscramble_close_attempts(typed, close):
    from backend.games.plugins.word_unscramble.game import is_close_attempt

    assert is_close_attempt(typed, "PENCIL") is close


def test_word_unscramble_skips_model_check_only_for_close_attempts(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    import backend.main as main
    from backend.games.plugins.word_unscramble.game import WORDS_BY_ID

    calls = []

    class RecordingSafetyService:
        async def check_user_input(self, *, text, use_classifier=True):
            calls.append((text, use_classifier))
            return SafetyAssessment(
                level=SafetyLevel.NONE,
                category=SafetyCategory.NONE,
                source="test",
            )

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        main.register_games()
        monkeypatch.setattr(main, "game_safety_service", RecordingSafetyService())

        async with sessions() as session:
            async with session.begin():
                await main.conversation_repository.create(
                    session=session, user_id="word-user", conversation_id="word-chat"
                )
            started = await main.start_game(
                game_id="word_unscramble",
                request=StartGameRequest(conversation_id="word-chat", preferences={"word_count": 2}),
                user_id="word-user",
                session=session,
            )
            letters = "".join(option.label for option in started.view.options)
            word = next(e["word"] for e in WORDS_BY_ID.values() if sorted(e["word"]) == sorted(letters))

            async def submit(text):
                return await main.perform_game_action(
                    session_id=started.session_id,
                    request=GameActionRequest(action=GameAction(type="submit_text", text=text)),
                    user_id="word-user",
                    session=session,
                )

            await submit(word[::-1].lower())  # a wrong arrangement of the tiles
            await submit("I feel dizzy")  # free text: must get the model check
            response = await submit(word.lower())  # right answer
            assert response.view.progress_text == "Word 2 of 2"

        await engine.dispose()

    asyncio.run(run())
    assert [use for _, use in calls] == [False, True, False]


def _money(amount):
    return f"${amount:.2f}" if amount != int(amount) or "." in str(amount) else f"${int(amount)}"


def _clock(hours, minutes, suffix=""):
    return f"{hours}:{minutes:02d}{suffix}"


# Every answer worked out again here, independently of content.json.
EVERYDAY_MATHS_EXPECTED = {
    "easy-shopping-total": _money(3 + 2),
    "easy-change": _money(10 - 6),
    "easy-bus": _clock(10, 0 + 15),
    "easy-water": str(2 * 3),
    "easy-eggs": str(6 * 2),
    "easy-cake": str(8 - 3),
    "easy-apples": _money(1 * 4),
    "easy-walk": _clock(9, 0 + 30),
    "easy-biscuits": str(20 // 2),
    "easy-weeks": str(7 * 2),
    "harder-change-cents": f"${10 - 4.50:.2f}",
    "harder-cafe": f"${3.20 + 2.80:.2f}",
    "harder-sale": _money(int(40 * (1 - 0.25))),
    "harder-train": _clock(*divmod(14 * 60 + 45 + 90, 60), " pm").replace("16:", "4:"),
    "harder-recipe": f"{200 * 2 // 4} g",
    "harder-bill": _money(12 // 3),
    "harder-distance": f"{2 * 7} km",
    "harder-bananas": f"${1.50 / 3:.2f}",
    "harder-appointment": _clock(*divmod(11 * 60 + 15 - 40, 60)),
    "harder-budget": f"${50 - 18.75:.2f}",
    "easy-stamps": _money(2 * 3),
    "easy-oranges": str(10 - 4),
    "easy-tea": str(2 + 2),
    "easy-lunch": str(60 - 30),
    "easy-socks": str(4 * 2),
    "easy-flowers": str(5 + 4),
    "easy-coins": _money(1 * 3 + 2),
    "easy-pizza": str(6 // 3),
    "easy-garden": str(3 * 5),
    "easy-library": str(7 - 2),
    "easy-film": _clock(7 + 2, 0),
    "easy-newspapers": _money(5 * 2),
    "easy-cards": str(4 + 3),
    "easy-muffins": str(12 - 9),
    "easy-minutes": str(60 * 2),
    "easy-change-five": _money(5 - 3),
    "easy-chairs": str(4 * 4),
    "easy-bus-stops": str(6 - 2),
    "easy-grapes": str(12 // 4),
    "easy-tomatoes": _money(2 * 2 + 1),
    "harder-change-twenty": f"${20 - 13.40:.2f}",
    "harder-groceries": f"${2.35 + 4.50 + 3.15:.2f}",
    "harder-half-price": _money(26 // 2),
    "harder-ten-percent": _money(60 - 60 // 10),
    "harder-recipe-triple": f"{150 * 6 // 2} g",
    "harder-timetable": _clock(*divmod(9 * 60 + 25, 60)),
    "harder-stew": _clock(*divmod(17 * 60 + 20 + 105, 60), " pm").replace("19:", "7:"),
    "harder-share-bill": f"${38 / 4:.2f}",
    "harder-lemons": f"${2.40 / 4:.2f}",
    "harder-savings": _money(15 * 6),
    "harder-walk-km": f"{25 * 6 // 10} km",
    "harder-parking": f"${1.20 * 3:.2f}",
    "harder-journey-length": "{} hour {} minutes".format(*divmod(12 * 60 + 15 - (10 * 60 + 50), 60)),
    "harder-tickets": f"${8.50 * 2:.2f}",
    "harder-egg-boxes": str(3 * 4 // 6),
    "harder-lamp-sale": _money(45 - 45 * 20 // 100),
    "harder-watering": f"{2 + 3 * 2}th",
    "harder-change-ten": f"${(1000 - 765) / 100:.2f}",
    "harder-film-end": _clock(*divmod(19 * 60 + 40 + 130, 60), " pm").replace("21:", "9:"),
    "harder-scones": f"{300 * 8 // 12} g",
}


def test_everyday_maths_content_is_correct():
    from backend.games.plugins.everyday_maths.game import LEVELS, QUESTIONS

    assert len({q["id"] for q in QUESTIONS}) == len(QUESTIONS)
    assert set(EVERYDAY_MATHS_EXPECTED) == {q["id"] for q in QUESTIONS}
    for level in LEVELS:
        assert sum(q["level"] == level for q in QUESTIONS) >= 5
    for q in QUESTIONS:
        labels = {o["id"]: o["label"] for o in q["options"]}
        assert len(labels) == 3 and len(set(labels.values())) == 3
        answer = labels[q["answer"]]
        assert answer == EVERYDAY_MATHS_EXPECTED[q["id"]], q["id"]
        assert answer in q["explanation"], q["id"]


def test_everyday_maths_levels_contract_and_perfect_score():
    from backend.games.plugins.everyday_maths.game import QUESTIONS_BY_ID, EverydayMathsGame

    async def act(game, state, **action):
        return await game.handle_action(state=state, action=GameAction(**action), user_context={})

    def right(state):
        return QUESTIONS_BY_ID[state["question_ids"][state["current_index"]]]["answer"]

    async def run():
        game = EverydayMathsGame()
        assert [level.id for level in game.definition.levels] == ["gentle", "harder"]
        for level in game.definition.levels:
            state = await game.create_initial_state(user_id="u", preferences=level.preferences)
            state = await game.validate_state(state)
            assert all(QUESTIONS_BY_ID[q]["level"] == level.id for q in state["question_ids"])
            view = await game.render(state=state, user_context={})
            assert view.type == "choice" and len(view.options) == 3
            assert view.progress_text == "Question 1 of 5"

        # Default is gentle; all right → perfect.
        state = await game.create_initial_state(user_id="u", preferences={})
        assert state["level"] == "gentle"
        while not await game.is_complete(state):
            state = await act(game, state, type="choose", option_id=right(state))
        summary = await game.render(state=state, user_context={})
        assert summary.perfect_score is True and "5 of 5" in summary.message

        # A wrong answer and a skip: feedback names the answer; not perfect.
        state = await game.create_initial_state(user_id="u", preferences={"level": "harder"})
        q = QUESTIONS_BY_ID[state["question_ids"][0]]
        wrong = next(o["id"] for o in q["options"] if o["id"] != q["answer"])
        state = await act(game, state, type="choose", option_id=wrong)
        answer_label = next(o["label"] for o in q["options"] if o["id"] == q["answer"])
        assert state["feedback"].startswith(f"Good try. The answer is {answer_label}.")
        state = await act(game, state, type="skip")
        assert "We skipped that one" in state["feedback"]
        while not await game.is_complete(state):
            state = await act(game, state, type="choose", option_id=right(state))
        summary = await game.render(state=state, user_context={})
        assert summary.perfect_score is False and "3 of 5" in summary.message

        with pytest.raises(ValueError):
            await game.create_initial_state(user_id="u", preferences={"level": "expert"})
        with pytest.raises(ValueError):
            await game.validate_state(dict(state, level="harder", question_ids=["easy-eggs"], option_orders=[["a", "b", "c"]]))

    asyncio.run(run())


def test_memory_lane_content_is_consistent():
    from backend.games.plugins.memory_lane.game import PROMPTS

    assert len({p["id"] for p in PROMPTS}) == len(PROMPTS) >= 3
    for prompt in PROMPTS:
        assert prompt["prompt"].strip() and prompt["follow_up"].strip()


def test_memory_lane_flow_privacy_and_safety():
    import json as _json

    from backend.games.plugins.memory_lane.game import MemoryLaneGame

    secret = "My grandmother's kitchen on Elm Street, 1962"

    async def act(game, state, **action):
        return await game.handle_action(state=state, action=GameAction(**action), user_context={})

    async def run():
        game = MemoryLaneGame()
        state = await game.validate_state(
            await game.create_initial_state(user_id="u", preferences={})
        )
        view = await game.render(state=state, user_context={})
        assert view.type == "text_input" and view.input_multiline is True
        assert view.progress_text == "Memory 1 of 3" and view.can_skip is True

        # Every typed answer gets the full safety check: no rules-only shortcut.
        assert await game.is_low_risk_text(state=state, text="pizza") is False

        # Topic 1: answer, then the follow-up, then on to topic 2.
        state = await act(game, state, type="submit_text", text=secret)
        follow_up = await game.render(state=state, user_context={})
        # The acknowledgement comes apart from the follow-up question.
        assert state["stage"] == "follow_up" and follow_up.feedback.startswith("Thank you")
        assert not follow_up.message.startswith("Thank you") and follow_up.feedback_correct is None
        state = await act(game, state, type="submit_text", text=secret)
        assert state["current_index"] == 1 and state["stage"] == "prompt"

        # Nothing the person wrote is kept in the saved state.
        assert "Elm Street" not in _json.dumps(state)

        # Topic 2: skip the follow-up; topic 3: skip straight away → finished.
        state = await act(game, state, type="submit_text", text="Gardening")
        state = await act(game, state, type="skip")
        assert state["current_index"] == 2 and "different one" in state["feedback"]
        state = await act(game, state, type="skip")
        assert await game.is_complete(state) and state["feedback"] is None
        summary = await game.render(state=state, user_context={})
        assert summary.type == "summary" and summary.perfect_score is False
        assert summary.message.startswith("Thank you for sharing these memories")

        # Skipping everything gets a reassuring ending, not a thank-you.
        state = await game.create_initial_state(user_id="u", preferences={"topic_count": 1})
        state = await act(game, state, type="skip")
        assert (await game.render(state=state, user_context={})).message.startswith("That is perfectly fine")

        # Stopping early.
        state = await game.create_initial_state(user_id="u", preferences={})
        state = await act(game, state, type="end")
        assert (await game.render(state=state, user_context={})).message.startswith("We stopped here")

        with pytest.raises(ValueError):
            await act(game, state, type="choose", option_id="a")

    asyncio.run(run())


def test_memory_lane_pictures_content_matches_files():
    from backend.games.plugins.memory_lane.game import PICTURES

    folder = Path(__file__).resolve().parents[1] / "media" / "games" / "memory-lane" / "pictures"
    assert len({p["id"] for p in PICTURES}) == len(PICTURES) >= 6
    for picture in PICTURES:
        assert (folder / picture["image"]).is_file(), picture["image"]
        assert picture["prompt"].strip() and picture["alt"].strip()
        assert picture["talking_points"] and all(t.strip() for t in picture["talking_points"])


def test_memory_lane_pictures_flow():
    from backend.games.plugins.memory_lane.game import MemoryLaneGame

    async def act(game, state, **action):
        return await game.handle_action(state=state, action=GameAction(**action), user_context={})

    async def run():
        game = MemoryLaneGame()
        levels = {level.id: level for level in game.definition.levels}
        assert list(levels) == ["words", "pictures"]

        # The words level is the game as before.
        state = await game.create_initial_state(user_id="u", preferences=levels["words"].preferences)
        assert (await game.render(state=state, user_context={})).type == "text_input"

        state = await game.validate_state(
            await game.create_initial_state(user_id="u", preferences=levels["pictures"].preferences)
        )
        assert state["mode"] == "pictures" and len(state["prompt_ids"]) == 6
        view = await game.render(state=state, user_context={})
        # A picture, a question and things to ask; one button on, nothing to type.
        assert view.type == "choice" and view.allow_text_input is False
        assert view.image_url.endswith(".svg") and view.image_alt
        assert view.talking_points and view.can_skip is False
        assert [o.id for o in view.options] == ["next"] and view.options[0].label == "Next picture"
        assert view.progress_text == "Picture 1 of 6"

        with pytest.raises(ValueError):
            await act(game, state, type="submit_text", text="hello")
        with pytest.raises(ValueError):
            await act(game, state, type="choose", option_id="other")

        for _ in range(5):
            state = await act(game, state, type="choose", option_id="next")
        last = await game.render(state=state, user_context={})
        assert last.options[0].label == "Finish" and last.progress_text == "Picture 6 of 6"
        state = await act(game, state, type="choose", option_id="next")
        assert await game.is_complete(state)
        summary = await game.render(state=state, user_context={})
        assert summary.type == "summary" and "last picture" in summary.message

        # Stopping part-way says how many were looked at.
        state = await game.create_initial_state(user_id="u", preferences={"mode": "pictures", "topic_count": 3})
        state = await act(game, state, type="choose", option_id="next")
        state = await act(game, state, type="end")
        assert "after 1 picture." in (await game.render(state=state, user_context={})).message

        # A saved game from before the picture mode (no "mode") still loads, in words.
        old = await game.create_initial_state(user_id="u", preferences={})
        old.pop("mode")
        assert (await game.validate_state(old))["mode"] == "words"

        with pytest.raises(ValueError):
            await game.create_initial_state(user_id="u", preferences={"mode": "video"})
        with pytest.raises(ValueError):
            await game.validate_state(dict(state, mode="words"))

    asyncio.run(run())


def test_picture_matching_levels_all_start():
    async def run():
        game = PictureMatchingGame()
        levels = game.definition.levels
        assert [level.id for level in levels] == ["easy", "medium", "hard"]
        for level in levels:
            state = await game.create_initial_state(
                user_id="user",
                preferences=level.preferences,
            )
            view = await game.render(state=state, user_context={})
            assert len(view.options) == level.preferences["number_of_pairs"] * 2

    asyncio.run(run())


def test_mismatch_renderer_only_offers_continue_and_game_controls(monkeypatch):
    captured_actions = []

    class FakeAction:
        def __init__(self, **kwargs):
            self.payload = kwargs["payload"]

    class FakeMessage:
        def __init__(self, **kwargs):
            pass

        async def send(self):
            return None

    class FakeAskActionMessage:
        def __init__(self, *, actions, **kwargs):
            self.actions = actions
            captured_actions.extend(actions)

        async def send(self):
            return {"payload": self.actions[0].payload}

    class FakeImage:
        def __init__(self, **kwargs):
            pass

    from frontend import game_renderer

    monkeypatch.setattr(game_renderer.cl, "Action", FakeAction)
    monkeypatch.setattr(game_renderer.cl, "Message", FakeMessage)
    monkeypatch.setattr(
        game_renderer.cl,
        "AskActionMessage",
        FakeAskActionMessage,
    )
    monkeypatch.setattr(game_renderer.cl, "Image", FakeImage)

    view = {
        "type": "card_grid",
        "title": "Picture Matching",
        "message": "These pictures are different. Choose Continue.",
        "progress_text": "Matched 0 of 2 pairs",
        "options": [
            {
                "id": "apple-1",
                "label": "Card 1",
                "description": "Selected. A red apple.",
                "image_url": "http://localhost/apple.svg",
            },
            {
                "id": "flower-1",
                "label": "Card 2",
                "description": "Selected. A pink flower.",
                "image_url": "http://localhost/flower.svg",
            },
            {
                "id": "bird-1",
                "label": "Card 3",
                "description": "Face-down card.",
                "image_url": "http://localhost/card-back.svg",
            },
            {
                "id": "continue",
                "label": "Continue",
            },
        ],
        "can_pause": True,
        "can_end": True,
    }

    async def run():
        result = await render_game_view(view)
        assert result == {"type": "choose", "option_id": "continue"}

    asyncio.run(run())
    assert [action.payload for action in captured_actions] == [
        {"type": "choose", "option_id": "continue"},
        {"type": "pause"},
        {"type": "end"},
    ]


def test_results_fit_the_two_lines_kept_for_them():
    """The result shown above each question has room for two lines (about
    130 characters at the large text size); longer ones push the answers
    down, which is what that room is there to stop."""
    import json as _json

    plugins = Path(__file__).resolve().parents[1] / "backend" / "games" / "plugins"
    too_long = []
    for game, lead in (
        ("trivia", "Good try. The answer was {}. "),
        ("everyday_maths", "Good try. The answer was {}. "),
        ("odd_one_out", "Good try. The odd one out was {}. "),
        ("what_comes_next", "Good try. Next comes {}. "),
    ):
        for item in _json.loads((plugins / game / "content.json").read_text(encoding="utf-8")):
            choices = item.get("options") or item.get("items")
            label = next(c["label"] for c in choices if c["id"] == item["answer"])
            text = lead.format(label) + item["explanation"]
            if len(text) > 125:
                too_long.append((game, item["id"], len(text)))
    assert not too_long


def test_what_comes_next_content_and_flow():
    from backend.games.plugins.what_comes_next.game import LEVELS, PUZZLES, WhatComesNextGame

    assert len({p["id"] for p in PUZZLES}) == len(PUZZLES)
    for level in LEVELS:
        assert sum(p["level"] == level for p in PUZZLES) >= 40
    for puzzle in PUZZLES:
        labels = [o["label"] for o in puzzle["options"]]
        assert len(set(labels)) == 3 and puzzle["answer"] in {o["id"] for o in puzzle["options"]}
        assert puzzle["sequence"].strip() and puzzle["explanation"].strip()
    # The right answer is not always listed in the same place.
    assert len({p["answer"] for p in PUZZLES}) == 3

    async def act(game, state, **action):
        return await game.handle_action(state=state, action=GameAction(**action), user_context={})

    async def run():
        game = WhatComesNextGame()
        assert [level.id for level in game.definition.levels] == ["gentle", "harder"]
        state = await game.validate_state(await game.create_initial_state(user_id="u", preferences={}))
        view = await game.render(state=state, user_context={})
        puzzle = PUZZLES[[p["id"] for p in PUZZLES].index(state["puzzle_ids"][0])]
        # The puzzles are drawn at random, and colour and shape ones come as pictures.
        assert view.type == ("image_choice" if puzzle.get("pictures") else "choice")
        assert view.message.endswith("What comes next?")
        assert len(view.options) == 3 and view.progress_text == "Pattern 1 of 5"

        state = await act(game, state, type="choose", option_id=puzzle["answer"])
        assert state["feedback_correct"] is True and state["feedback"].startswith("That’s right!")
        wrong = next(o for o in state["option_orders"][1] if o != PUZZLES[[p["id"] for p in PUZZLES].index(state["puzzle_ids"][1])]["answer"])
        state = await act(game, state, type="choose", option_id=wrong)
        assert state["feedback_correct"] is False and state["feedback"].startswith("Good try. Next comes")
        state = await act(game, state, type="skip")
        state = await act(game, state, type="end")
        summary = await game.render(state=state, user_context={})
        assert summary.type == "summary" and "You tried 2 patterns and got 1 right" in summary.message

        # Colour and shape patterns come as pictures, each with its word.
        media = Path(__file__).resolve().parents[1] / "media" / "games"
        pictured = [p for p in PUZZLES if p.get("pictures")]
        assert {p["id"] for p in pictured} >= {"easy-colours", "easy-shapes", "harder-two-and-one"}
        for puzzle in pictured:
            assert all((media / path).is_file() for path in puzzle["pictures"].values())
            level_state = await game.create_initial_state(
                user_id="u",
                preferences={"level": puzzle["level"]},
                recently_seen=[p["id"] for p in PUZZLES if p["id"] != puzzle["id"]],
            )
            assert level_state["puzzle_ids"][0] == puzzle["id"] or puzzle["id"] in level_state["puzzle_ids"]
            index = level_state["puzzle_ids"].index(puzzle["id"])
            picture_view = await game.render(state=dict(level_state, current_index=index), user_context={})
            assert picture_view.type == "image_choice" and picture_view.message == "What comes next?"
            assert [s.label for s in picture_view.sequence] == [
                w.strip().capitalize() for w in puzzle["sequence"].split(",")
            ]
            assert all(o.image_url and s.image_url for o, s in zip(picture_view.options, picture_view.sequence))

        harder = await game.create_initial_state(user_id="u", preferences={"level": "harder"})
        assert all(p.startswith("harder-") for p in harder["puzzle_ids"])
        with pytest.raises(ValueError):
            await game.create_initial_state(user_id="u", preferences={"level": "expert"})

    asyncio.run(run())


def test_sort_it_out_content_and_flow():
    from backend.games.plugins.sort_it_out.game import MAX_ITEMS, THEMES, THEMES_BY_ID, SortItOutGame

    media = Path(__file__).resolve().parents[1] / "media" / "games"
    assert len(THEMES) >= 15
    for theme in THEMES:
        groups = {g["id"] for g in theme["groups"]}
        assert len(groups) == 2
        # More pictures than a game shows, so the next time round differs.
        assert len(theme["items"]) >= 12
        for item in theme["items"]:
            assert item["group"] in groups and (media / item["image"]).is_file(), item["image"]
            assert item["says"].endswith(".") and len("Good try. " + item["says"]) <= 125
        for group in groups:
            assert sum(i["group"] == group for i in theme["items"]) >= 3

    async def act(game, state, **action):
        return await game.handle_action(state=state, action=GameAction(**action), user_context={})

    async def run():
        game = SortItOutGame()
        state = await game.validate_state(await game.create_initial_state(user_id="u", preferences={}))
        theme = THEMES_BY_ID[state["theme_id"]]
        assert len(state["item_ids"]) == min(MAX_ITEMS, len(theme["items"]))
        view = await game.render(state=state, user_context={})
        # A picture, its name and the question, and the theme's two groups.
        assert view.type == "choice" and view.image_url.endswith(".svg") and view.image_alt
        assert view.message.endswith(theme["question"])
        assert [o.id for o in view.options] == [g["id"] for g in theme["groups"]]

        items = {i["id"]: i for i in theme["items"]}
        first = items[state["item_ids"][0]]
        state = await act(game, state, type="choose", option_id=first["group"])
        assert state["feedback_correct"] is True and first["says"] in state["feedback"]
        second = items[state["item_ids"][1]]
        other = next(g["id"] for g in theme["groups"] if g["id"] != second["group"])
        state = await act(game, state, type="choose", option_id=other)
        assert state["feedback_correct"] is False and state["feedback"] == f"Good try. {second['says']}"
        with pytest.raises(ValueError):
            await act(game, state, type="choose", option_id="nonsense")
        while not state["finished"]:
            state = await act(game, state, type="skip")
        summary = await game.render(state=state, user_context={})
        assert summary.type == "summary" and summary.perfect_score is False

        # The theme is what a next game varies: an unseen one comes first.
        seen = [t["id"] for t in THEMES[:-1]]
        fresh = await game.create_initial_state(user_id="u", preferences={}, recently_seen=seen)
        assert fresh["theme_id"] == THEMES[-1]["id"]
        assert game.seen_item_ids(fresh) == [THEMES[-1]["id"]]

    asyncio.run(run())


def test_pick_fresh_prefers_unseen_then_longest_ago():
    import random as _random

    from backend.games.core.variety import pick_fresh, reached

    rng = _random.Random(1)
    pool = ["a", "b", "c", "d", "e", "f"]
    # Most recent first: c and d just now, a and b before that.
    picked = pick_fresh(pool, 3, ["c", "d", "a", "b"], rng=rng)
    assert set(picked) == {"e", "f", "b"}  # the two unseen, then b (seen longest ago)
    assert len(pick_fresh(pool, 6, ["a"] * 3, rng=rng)) == 6
    assert set(pick_fresh(pool, 2, ["zzz"], rng=rng)) <= set(pool)
    with pytest.raises(ValueError):
        pick_fresh(pool, 7)

    assert reached(["a", "b", "c"], 1, False) == ["a", "b"]
    assert reached(["a", "b", "c"], 3, True) == ["a", "b", "c"]
    assert reached(["a", "b", "c"], 0, True) == []


def test_new_games_avoid_what_the_player_saw_recently():
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        registry = GameRegistry()
        registry.register(TriviaGame())
        service = GameService(repository=GameSessionRepository(), registry=registry)
        from backend.games.plugins.trivia.game import QUESTIONS

        async with sessions() as session:
            async with session.begin():
                session.add(User(id="user"))
                session.add(User(id="other"))

            async def start(user_id):
                record, _ = await service.start_game(
                    session=session,
                    game_id="friendly_trivia",
                    user_id=user_id,
                    conversation_id=None,
                    preferences={},
                    user_context={},
                )
                return record

            async def finish(record):
                # Answer every question with the first option shown.
                state = record["state"]
                while not state["finished"]:
                    view = await TriviaGame().render(state=state, user_context={})
                    updated, _ = await service.perform_action(
                        session=session,
                        session_id=record["id"],
                        user_id=record["user_id"],
                        action=GameAction(type="choose", option_id=view.options[0].id),
                        user_context={},
                    )
                    state = updated["state"]
                return state

            seen: list[str] = []
            # Played back to back, games repeat nothing until the pool runs out.
            for _ in range(len(QUESTIONS) // 5):
                state = await finish(await start("user"))
                assert not set(state["question_ids"]) & set(seen)
                seen += state["question_ids"]
            # Another player's games are not theirs.
            other = await start("other")
            assert len(other["state"]["question_ids"]) == 5

    asyncio.run(run())


def test_game_service_persists_and_owns_sessions():
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)

        registry = GameRegistry()
        registry.register(TriviaGame())
        registry.register(PictureMatchingGame())
        from backend.games.plugins.odd_one_out.game import OddOneOutGame

        registry.register(OddOneOutGame())
        assert registry.contains("picture_matching")
        assert registry.contains("odd_one_out")
        service = GameService(
            repository=GameSessionRepository(),
            registry=registry,
        )

        async with sessions() as session:
            async with session.begin():
                session.add(User(id="user"))
                session.add(Conversation(id="conversation", user_id="user"))

            record, view = await service.start_game(
                session=session,
                game_id="friendly_trivia",
                user_id="user",
                conversation_id="conversation",
                preferences={"question_count": 2},
                user_context={},
            )
            assert view.type == "choice"

            with pytest.raises(HTTPException) as error:
                await service.get_session(
                    session=session,
                    session_id=record["id"],
                    user_id="someone-else",
                    user_context={},
                )
            assert error.value.status_code == 404

            paused, paused_view = await service.perform_action(
                session=session,
                session_id=record["id"],
                user_id="user",
                action=GameAction(type="pause"),
                user_context={},
            )
            assert paused["status"] == "paused"
            assert paused_view.type == "choice"

            resumed, _ = await service.perform_action(
                session=session,
                session_id=record["id"],
                user_id="user",
                action=GameAction(type="resume"),
                user_context={},
            )
            assert resumed["status"] == "active"

            ended, end_view = await service.perform_action(
                session=session,
                session_id=record["id"],
                user_id="user",
                action=GameAction(type="end"),
                user_context={},
            )
            assert ended["status"] == "cancelled"
            assert end_view.type == "summary"

            matching_record, matching_view = await service.start_game(
                session=session,
                game_id="picture_matching",
                user_id="user",
                conversation_id="conversation",
                preferences={"number_of_pairs": 2},
                user_context={},
            )
            assert matching_view.type == "card_grid"
            cancelled, matching_summary = await service.perform_action(
                session=session,
                session_id=matching_record["id"],
                user_id="user",
                action=GameAction(type="end"),
                user_context={},
            )
            assert cancelled["status"] == "cancelled"
            assert matching_summary.type == "summary"

            odd_record, odd_view = await service.start_game(
                session=session,
                game_id="odd_one_out",
                user_id="user",
                conversation_id="conversation",
                preferences={},
                user_context={},
            )
            assert odd_view.progress_text == "Round 1 of 5"
            reopened, reopened_view = await service.get_session(
                session=session,
                session_id=odd_record["id"],
                user_id="user",
                user_context={},
            )
            # The shuffled order survives a reload.
            assert [o.id for o in reopened_view.options] == [o.id for o in odd_view.options]

        await engine.dispose()

    asyncio.run(run())


def test_game_api_pauses_on_safety_concern(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    import backend.main as main

    class FakeGameSafetyService:
        async def check_user_input(self, *, text, use_classifier=True):
            assert text == "I feel unwell."
            assert use_classifier is True  # quiz answers always get the full check
            return SafetyAssessment(
                level=SafetyLevel.URGENT,
                category=SafetyCategory.MEDICAL,
                source="test",
                response_message="Let’s pause and get support.",
            )

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        main.register_games()
        monkeypatch.setattr(
            main,
            "game_safety_service",
            FakeGameSafetyService(),
        )

        async with sessions() as session:
            # start_game no longer creates conversations implicitly.
            async with session.begin():
                await main.conversation_repository.create(
                    session=session,
                    user_id="safety-user",
                    conversation_id="game-chat",
                )
            started = await main.start_game(
                game_id="friendly_trivia",
                request=StartGameRequest(
                    conversation_id="game-chat",
                    preferences={"question_count": 2},
                ),
                user_id="safety-user",
                session=session,
            )
            response = await main.perform_game_action(
                session_id=started.session_id,
                request=GameActionRequest(
                    action=GameAction(
                        type="submit_text",
                        text="I feel unwell.",
                    )
                ),
                user_id="safety-user",
                session=session,
            )
            assert response.status == "paused"
            assert response.safety_message == "Let’s pause and get support."

        await engine.dispose()

    asyncio.run(run())


def test_games_page_sessions_need_no_conversation(monkeypatch):
    """Games started from the Games page belong to no conversation; a flagged
    typed answer is still logged, linked to the game instead."""
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    from sqlalchemy import select

    import backend.main as main
    from backend.database.models import SafetyEvent
    from backend.safety.repository import SafetyEventRepository

    levels = iter([SafetyLevel.CAUTION, SafetyLevel.URGENT])

    class ScriptedSafety:
        async def check_user_input(self, *, text, use_classifier=True):
            return SafetyAssessment(
                level=next(levels),
                category=SafetyCategory.OTHER,
                source="test",
                response_message="Support message.",
            )

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        main.register_games()
        monkeypatch.setattr(main, "game_safety_service", ScriptedSafety())
        monkeypatch.setattr(main, "safety_event_repository", SafetyEventRepository())

        async with sessions() as session:
            # No conversation exists or is given.
            started = await main.start_game(
                game_id="memory_lane",
                request=StartGameRequest(preferences={}),
                user_id="games-page-user",
                session=session,
            )
            assert started.status == "active"

            reopened = await main.get_game_session(
                session_id=started.session_id, user_id="games-page-user", session=session
            )
            assert reopened.view.progress_text == "Memory 1 of 3"

            async def submit(text):
                return await main.perform_game_action(
                    session_id=started.session_id,
                    request=GameActionRequest(action=GameAction(type="submit_text", text=text)),
                    user_id="games-page-user",
                    session=session,
                )

            caution = await submit("He passed away last year.")
            assert caution.status == "active" and caution.safety_message == "Support message."
            urgent = await submit("I feel very unwell.")
            assert urgent.status == "paused"

            async with session.begin():
                events = (await session.execute(select(SafetyEvent))).scalars().all()
            # Both flagged answers were saved, linked to the game, not a conversation.
            assert [e.level for e in events] == ["caution", "urgent"]
            assert all(e.conversation_id is None for e in events)
            assert all(str(e.game_session_id) == started.session_id for e in events)

            # A conversation that does not exist is still rejected.
            with pytest.raises(HTTPException) as error:
                await main.start_game(
                    game_id="memory_lane",
                    request=StartGameRequest(conversation_id="missing", preferences={}),
                    user_id="games-page-user",
                    session=session,
                )
            assert error.value.status_code == 404

        await engine.dispose()

    asyncio.run(run())


def test_game_api_caution_continues_with_a_note(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    import backend.main as main

    recorded = []

    class CautionSafetyService:
        async def check_user_input(self, *, text, use_classifier=True):
            return SafetyAssessment(
                level=SafetyLevel.CAUTION,
                category=SafetyCategory.OTHER,
                source="test",
                response_message="I'm sorry for your loss.",
            )

    class RecordingEvents:
        async def record(self, *, user_id, conversation_id, assessment, session, game_session_id=None):
            assert game_session_id  # every flagged game answer names its game
            recorded.append((conversation_id, assessment.level))

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        main.register_games()
        monkeypatch.setattr(main, "game_safety_service", CautionSafetyService())
        monkeypatch.setattr(main, "safety_event_repository", RecordingEvents())

        async with sessions() as session:
            async with session.begin():
                await main.conversation_repository.create(
                    session=session, user_id="caution-user", conversation_id="lane-chat"
                )
            started = await main.start_game(
                game_id="memory_lane",
                request=StartGameRequest(conversation_id="lane-chat", preferences={}),
                user_id="caution-user",
                session=session,
            )
            response = await main.perform_game_action(
                session_id=started.session_id,
                request=GameActionRequest(
                    action=GameAction(type="submit_text", text="He passed away last spring.")
                ),
                user_id="caution-user",
                session=session,
            )
            # The game carries on to the follow-up question, with the note alongside.
            assert response.status == "active"
            assert response.safety_message == "I'm sorry for your loss."
            assert response.view.feedback.startswith("Thank you")
            assert recorded == [("lane-chat", SafetyLevel.CAUTION)]

        await engine.dispose()

    asyncio.run(run())


def test_feedback_comes_apart_from_the_next_question():
    """A right or wrong answer's feedback is its own field, marked right or not,
    and the next question is just the question (they were one block of text)."""
    from backend.games.plugins.trivia.game import QUESTIONS_BY_ID

    async def run():
        game = TriviaGame()
        state = await game.create_initial_state(user_id="u", preferences={"question_count": 3})
        first = QUESTIONS_BY_ID[state["question_ids"][0]]
        view = await game.render(state=state, user_context={})
        assert view.feedback is None and view.message == first["question"]

        # Right: a tick-worthy result, and the next question on its own.
        state = await game.handle_action(
            state=state, action=GameAction(type="choose", option_id=first["answer"]), user_context={}
        )
        view = await game.render(state=state, user_context={})
        second = QUESTIONS_BY_ID[state["question_ids"][1]]
        assert view.feedback.startswith("That is correct.") and view.feedback_correct is True
        assert view.message == second["question"]

        # Wrong: says plainly what the answer was.
        wrong = next(o["id"] for o in second["options"] if o["id"] != second["answer"])
        right_label = next(o["label"] for o in second["options"] if o["id"] == second["answer"])
        state = await game.handle_action(state=state, action=GameAction(type="choose", option_id=wrong), user_context={})
        view = await game.render(state=state, user_context={})
        assert view.feedback.startswith(f"Good try. The answer was {right_label}.")
        assert view.feedback_correct is False

        # A skip is neither right nor wrong; stopping early shows no feedback.
        state = await game.handle_action(state=state, action=GameAction(type="skip"), user_context={})
        view = await game.render(state=state, user_context={})
        assert view.type == "summary" and view.feedback == "We skipped that question."
        assert view.feedback_correct is None

    asyncio.run(run())


def test_picture_matching_result_comes_apart_from_what_to_do_next():
    async def run():
        game = PictureMatchingGame()
        state = await game.create_initial_state(user_id="u", preferences={"number_of_pairs": 3})
        cards = state["cards"]
        first = cards[0]
        twin = next(c for c in cards[1:] if c["pair_id"] == first["pair_id"])
        other = next(c for c in cards if c["pair_id"] != first["pair_id"])

        state = await game.handle_action(state=state, action=GameAction(type="choose", option_id=first["id"]), user_context={})
        view = await game.render(state=state, user_context={})
        assert view.feedback is None and view.message == "Choose one more card."

        state = await game.handle_action(state=state, action=GameAction(type="choose", option_id=twin["id"]), user_context={})
        view = await game.render(state=state, user_context={})
        assert view.feedback == "You found a matching pair!" and view.feedback_correct is True
        assert view.message == "Choose another pair when you are ready."

        other_twin = next(c for c in cards if c["pair_id"] == other["pair_id"] and c["id"] != other["id"])
        third = next(c for c in cards if c["pair_id"] not in {first["pair_id"], other["pair_id"]})
        state = await game.handle_action(state=state, action=GameAction(type="choose", option_id=other["id"]), user_context={})
        state = await game.handle_action(state=state, action=GameAction(type="choose", option_id=third["id"]), user_context={})
        view = await game.render(state=state, user_context={})
        assert view.feedback == "These pictures are different." and view.feedback_correct is False
        assert view.message.startswith("Take your time.")
        assert other_twin  # the board still holds the rest of each pair

    asyncio.run(run())


def test_progress_numbers_and_early_end_score():
    """Progress as numbers for the dots, and stopping early gives the score so far."""
    from backend.games.core.progress import stopped_message
    from backend.games.plugins.trivia.game import QUESTIONS_BY_ID

    assert stopped_message("We stopped the quiz.", answered=0, right=0, noun="question", nouns="questions") == (
        "We stopped the quiz. You can play again any time."
    )
    assert stopped_message("We stopped the game.", answered=1, right=1, noun="word", nouns="words", verb="tried") == (
        "We stopped the game. You tried 1 word and got 1 right. You can play again any time."
    )

    async def run():
        game = TriviaGame()
        state = await game.create_initial_state(user_id="u", preferences={"question_count": 4})
        view = await game.render(state=state, user_context={})
        assert (view.progress_done, view.progress_total) == (0, 4)

        first = QUESTIONS_BY_ID[state["question_ids"][0]]
        second = QUESTIONS_BY_ID[state["question_ids"][1]]
        wrong = next(o["id"] for o in second["options"] if o["id"] != second["answer"])
        state = await game.handle_action(state=state, action=GameAction(type="choose", option_id=first["answer"]), user_context={})
        state = await game.handle_action(state=state, action=GameAction(type="choose", option_id=wrong), user_context={})
        view = await game.render(state=state, user_context={})
        assert (view.progress_done, view.progress_total) == (2, 4)

        state = await game.handle_action(state=state, action=GameAction(type="end"), user_context={})
        view = await game.render(state=state, user_context={})
        assert view.message == "We stopped the quiz. You answered 2 questions and got 1 right. You can play again any time."
        assert view.progress_total is None  # no dots on the summary

        matching = PictureMatchingGame()
        state = await matching.create_initial_state(user_id="u", preferences={"number_of_pairs": 3})
        first_card = state["cards"][0]
        twin = next(c for c in state["cards"][1:] if c["pair_id"] == first_card["pair_id"])
        for card in (first_card, twin):
            state = await matching.handle_action(state=state, action=GameAction(type="choose", option_id=card["id"]), user_context={})
        view = await matching.render(state=state, user_context={})
        assert (view.progress_done, view.progress_total) == (1, 3)
        state = await matching.handle_action(state=state, action=GameAction(type="end"), user_context={})
        view = await matching.render(state=state, user_context={})
        assert view.message == "We stopped the game. You found 1 of 3 pairs. You can play again any time."

    asyncio.run(run())


def test_picture_cards_carry_their_state():
    """Each card says how to draw it: face down, turned up, a mismatch or matched."""

    async def run():
        game = PictureMatchingGame()
        state = await game.create_initial_state(user_id="u", preferences={"number_of_pairs": 2})
        view = await game.render(state=state, user_context={})
        assert {o.state for o in view.options} == {"face_down"}

        cards = state["cards"]
        first = cards[0]
        twin = next(c for c in cards[1:] if c["pair_id"] == first["pair_id"])
        other = next(c for c in cards if c["pair_id"] != first["pair_id"])
        state = await game.handle_action(state=state, action=GameAction(type="choose", option_id=first["id"]), user_context={})
        view = await game.render(state=state, user_context={})
        assert next(o for o in view.options if o.id == first["id"]).state == "selected"

        state = await game.handle_action(state=state, action=GameAction(type="choose", option_id=other["id"]), user_context={})
        view = await game.render(state=state, user_context={})
        by_id = {o.id: o.state for o in view.options}
        assert by_id[first["id"]] == by_id[other["id"]] == "mismatch"

        for card in (first, twin):
            state = await game.handle_action(state=state, action=GameAction(type="choose", option_id=card["id"]), user_context={})
        view = await game.render(state=state, user_context={})
        by_id = {o.id: o.state for o in view.options}
        assert by_id[first["id"]] == by_id[twin["id"]] == "matched"
        assert by_id[other["id"]] == "face_down"

    asyncio.run(run())


def test_end_screen_marks_each_answer():
    """The end screen has one mark per question reached; play never shows them."""
    from backend.games.plugins.trivia.game import QUESTIONS_BY_ID

    async def play(choices):
        game = TriviaGame()
        state = await game.create_initial_state(user_id="u", preferences={"question_count": 3})
        for choice in choices:
            view = await game.render(state=state, user_context={})
            assert view.result_marks is None  # never while playing
            if choice == "end":
                state = await game.handle_action(state=state, action=GameAction(type="end"), user_context={})
                break
            if choice == "skip":
                state = await game.handle_action(state=state, action=GameAction(type="skip"), user_context={})
                continue
            question = QUESTIONS_BY_ID[state["question_ids"][state["current_index"]]]
            option = question["answer"] if choice == "right" else next(
                o["id"] for o in question["options"] if o["id"] != question["answer"]
            )
            state = await game.handle_action(state=state, action=GameAction(type="choose", option_id=option), user_context={})
        return await game.render(state=state, user_context={})

    async def run():
        assert (await play(["right", "wrong", "skip"])).result_marks == [True, False, False]
        assert (await play(["right", "end"])).result_marks == [True]
        assert (await play(["end"])).result_marks is None

    asyncio.run(run())
