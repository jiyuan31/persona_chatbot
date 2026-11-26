import asyncio
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.database.base import Base
from backend.database.models import Conversation, User
from backend.games.core.models import GameAction
from backend.games.core.reactions import LONGEST_MISS, MISS, RIGHT

# Any style's ways of saying right / missed (games/core/reactions.py).
RIGHT_LEADS = tuple({lead for leads in RIGHT.values() for lead in leads})
MISS_LEADS = tuple({lead for leads in MISS.values() for lead in leads})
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
        assert state["feedback"].startswith(RIGHT_LEADS)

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
        assert state["feedback"].startswith(MISS_LEADS)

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
        GIVE_UP_AFTER,
        HELP_EVERY,
        WORDS_BY_ID,
        WordUnscrambleGame,
        hint_steps,
    )

    def entry(state):
        return WORDS_BY_ID[state["word_ids"][state["current_index"]]]

    def word(state):
        return entry(state)["word"]

    async def act(game, state, **action):
        return await game.handle_action(state=state, action=GameAction(**action), user_context={})

    async def run():
        game = WordUnscrambleGame()
        # The first word has a picture to give as a clue.
        with_picture = next(w for w in WORDS_BY_ID if WORDS_BY_ID[w].get("picture"))
        others = [w for w in WORDS_BY_ID if w != with_picture]
        state = await game.create_initial_state(user_id="u", preferences={"word_count": 1}, recently_seen=others)
        state = await game.validate_state(state)
        view = await game.render(state=state, user_context={})
        assert view.type == "text_input"
        assert view.can_hint is True and view.image_url is None
        letters = "".join(option.label for option in view.options)
        assert sorted(letters) == sorted(word(state)) and letters != word(state)

        # Always a way through: the first letter, then the picture, then a
        # letter at a time, until only the last letter is left to place.
        steps = hint_steps(entry(state))
        assert steps[:2] == ["letter", "picture"] and steps.count("letter") == len(word(state)) - 1
        state = await act(game, state, type="hint")
        hinted = await game.render(state=state, user_context={})
        assert f"starts with {word(state)[0]}." in hinted.message and hinted.image_url is None
        state = await act(game, state, type="hint")
        hinted = await game.render(state=state, user_context={})
        assert hinted.image_url.endswith(entry(state)["picture"])
        # The picture's description does not give the word away.
        assert word(state).lower() not in (hinted.image_alt or "").lower()
        for _ in steps[2:]:
            state = await act(game, state, type="hint")
        hinted = await game.render(state=state, user_context={})
        assert " ".join(word(state)[:-1]) in hinted.message and hinted.can_hint is False
        with pytest.raises(ValueError):
            await act(game, state, type="hint")

        state = await game.create_initial_state(user_id="u", preferences={"word_count": 4})
        state = await game.validate_state(state)
        assert (await game.render(state=state, user_context={})).progress_text == "Word 1 of 4"
        # Word 1: answers are case- and space-insensitive.
        state = await act(game, state, type="hint")
        state = await act(game, state, type="submit_text", text=f"  {word(state).lower()} ")
        assert state["current_index"] == 1 and state["responses"][0]["solved"] is True
        assert state["hints_used"] == 0  # reset for the next word

        # Word 2: wrong tries never end the word; every third brings a hint
        # by itself. Only after many is the word shown.
        answer = word(state)
        for attempt in range(1, GIVE_UP_AFTER):
            state = await act(game, state, type="submit_text", text="nope")
            assert state["current_index"] == 1
            if attempt % HELP_EVERY == 0:
                assert state["feedback"].startswith("Not quite. Here’s ")
                assert state["hints_used"] == attempt // HELP_EVERY
            else:
                assert state["feedback"] == "Not quite. Have another go, or ask for a hint."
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


def _ampm(minutes_since_midnight):
    hours, minutes = divmod(minutes_since_midnight, 60)
    return f"{hours if hours <= 12 else hours - 12}:{minutes:02d} {'am' if hours < 12 else 'pm'}"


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
    # The scenes (scenes.json): a trip to the shops, baking day, ...
    "shop-bread-milk": _money(3 + 2),
    "shop-apples": _money(1 * 4),
    "shop-eggs": str(6 * 2),
    "shop-change": _money(10 - 7),
    "shop-bags": str(9 // 3),
    "bake-eggs": str(2 * 3),
    "bake-tray": str(12 - 9),
    "bake-oven": _clock(2, 0 + 20),
    "bake-share": str(12 // 4),
    "bake-left": str(12 - 7),
    "bus-next": _clock(10, 0 + 15),
    "bus-fare": _money(2 * 2),
    "bus-stops": str(8 - 3),
    "bus-ride": _clock(10, 15 + 25),
    "bus-seats": str(10 * 4),
    "tea-cups": str(4 + 1),
    "tea-cake": str(10 - 5 * 2),
    "tea-biscuits": str(20 // 2),
    "tea-start": str(60 - 30),
    "tea-pots": str(8 // 4),
    "garden-rows": str(3 * 5),
    "garden-pots": str(10 - 6),
    "garden-seeds": _money(3 * 2),
    "garden-water": f"{10 + 10} minutes",
    "garden-roses": str(6 + 5),
    "post-stamps": _money(6 * 1),
    "post-cards": str(4 + 3),
    "post-parcel": _money(20 - 5),
    "post-queue": str(6 - 2),
    "post-closing": f"{5 - 4} hour",
    "weekly-total": f"${2.35 + 4.50 + 3.15:.2f}",
    "weekly-bananas": f"${1.50 / 3:.2f}",
    "weekly-change": f"${20 - 13.40:.2f}",
    "weekly-offer": f"${1.20 * 3 - 3:.2f}",
    "weekly-budget": f"${50 - 43.75:.2f}",
    "sale-quarter": _money(int(40 * (1 - 0.25))),
    "sale-half": _money(26 // 2),
    "sale-ten": _money(60 - 60 // 10),
    "sale-twenty": _money(45 - 45 * 20 // 100),
    "sale-spent": _money(54 + 36),
    "trip-arrive": _ampm(9 * 60 + 45 + 90),
    "trip-tickets": f"${18.50 * 2:.2f}",
    "trip-set-off": _ampm(9 * 60 + 45 - 25),
    "trip-by-the-sea": "{} hours {} minutes".format(*divmod((16 * 60 + 45) - (11 * 60 + 15), 60)),
    "trip-chips": f"${9.75 * 2:.2f}",
    "cook-flour": f"{200 * 2 // 4} g",
    "cook-rice": f"{150 * 6 // 2} g",
    "cook-stew": _ampm(17 * 60 + 20 + 105),
    "cook-eggs": str(3 * 4 // 6),
    "cook-scones": f"{300 * 8 // 12} g",
    "lunch-coffee": f"${3.20 + 2.80:.2f}",
    "lunch-share": f"${38 / 4:.2f}",
    "lunch-tip": f"${38 * 0.10:.2f}",
    "lunch-parking": f"${1.20 * 3:.2f}",
    "lunch-length": "{} hour {} minutes".format(*divmod(14 * 60 + 15 - (12 * 60 + 50), 60)),
    "week-walk": f"{25 * 6 // 10} km",
    "week-save": _money(15 * 6),
    "week-watering": f"{2 + 3 * 2}th",
    "week-appointment": _clock(*divmod(11 * 60 + 15 - 40, 60)),
    "week-film": _ampm(19 * 60 + 40 + 130),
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


def test_everyday_maths_scenes_are_whole():
    from backend.games.plugins.everyday_maths.game import ACTIVE, QUESTIONS_BY_ID, SCENES

    for level in ("gentle", "harder"):
        assert sum(s["level"] == level for s in SCENES) >= 5
    in_scenes = [q for s in SCENES for q in s["question_ids"]]
    # Every active question is in exactly one scene, of its own level, with a hint.
    assert sorted(in_scenes) == sorted(q["id"] for q in ACTIVE)
    for scene in SCENES:
        assert len(scene["question_ids"]) == 5 and scene["intro"] and scene["outro"]
        for qid in scene["question_ids"]:
            q = QUESTIONS_BY_ID[qid]
            assert q["scene"] == scene["id"] and q["level"] == scene["level"]
            # A hint sets out a first step, never the result.
            assert q["hint"] and "=" not in q["hint"], qid
            help_line = f"Not quite. Let’s work it out together. {q['hint']} Have another go."
            assert len(help_line) <= 125, qid


def test_everyday_maths_levels_contract_and_perfect_score():
    from backend.games.plugins.everyday_maths.game import QUESTIONS_BY_ID, SCENES_BY_ID, EverydayMathsGame

    async def act(game, state, **action):
        return await game.handle_action(state=state, action=GameAction(**action), user_context={})

    def right(state):
        return QUESTIONS_BY_ID[state["question_ids"][state["current_index"]]]["answer"]

    def wrong(state):
        q = QUESTIONS_BY_ID[state["question_ids"][state["current_index"]]]
        return [o["id"] for o in q["options"] if o["id"] != q["answer"]]

    async def run():
        game = EverydayMathsGame()
        assert [level.id for level in game.definition.levels] == ["gentle", "harder"]
        for level in game.definition.levels:
            state = await game.create_initial_state(user_id="u", preferences=level.preferences)
            state = await game.validate_state(state)
            scene = SCENES_BY_ID[state["scene_id"]]
            # A game is one scene, its steps in order.
            assert scene["level"] == level.id and state["question_ids"] == scene["question_ids"]
            view = await game.render(state=state, user_context={})
            assert view.type == "choice" and len(view.options) == 3
            assert view.progress_text == f"{scene['title']} · step 1 of 5"
            assert view.message.startswith(scene["intro"])

        # Default is gentle; all right → perfect, ending with the scene's close.
        state = await game.create_initial_state(user_id="u", preferences={})
        assert state["level"] == "gentle"
        while not await game.is_complete(state):
            state = await act(game, state, type="choose", option_id=right(state))
        summary = await game.render(state=state, user_context={})
        assert summary.perfect_score is True and "5 of 5" in summary.message
        assert summary.message.startswith(SCENES_BY_ID[state["scene_id"]]["outro"])

        # A wrong answer: worked out together. The hint, the answer tried set
        # aside, and another go; no step forward and no mark against yet.
        state = await game.create_initial_state(user_id="u", preferences={"level": "harder"})
        q = QUESTIONS_BY_ID[state["question_ids"][0]]
        first_wrong, second_wrong = wrong(state)
        state = await act(game, state, type="choose", option_id=first_wrong)
        assert state["current_index"] == 0 and state["responses"] == []
        assert state["feedback"] == f"Not quite. Let’s work it out together. {q['hint']} Have another go."
        view = await game.render(state=state, user_context={})
        assert [o.disabled for o in view.options] == [o.id == first_wrong for o in view.options]
        with pytest.raises(ValueError):
            await act(game, state, type="choose", option_id=first_wrong)
        # Right on the second go: worked out, with a tick, but not right first time.
        state = await act(game, state, type="choose", option_id=right(state))
        assert state["feedback"].startswith("That’s it, you worked it out.") and state["feedback_correct"] is True
        assert state["responses"][-1]["correct"] is False and state["responses"][-1]["worked_out"] is True
        assert state["helping"] is False and state["ruled_out"] == []

        # Wrong twice: then the answer, as before.
        first_wrong, second_wrong = wrong(state)
        q = QUESTIONS_BY_ID[state["question_ids"][state["current_index"]]]
        state = await act(game, state, type="choose", option_id=first_wrong)
        state = await act(game, state, type="choose", option_id=second_wrong)
        answer_label = next(o["label"] for o in q["options"] if o["id"] == q["answer"])
        assert state["feedback"].startswith(MISS_LEADS) and f" The answer is {answer_label}." in state["feedback"]
        assert state["current_index"] == 2

        state = await act(game, state, type="skip")
        assert "We skipped that one" in state["feedback"]
        while not await game.is_complete(state):
            state = await act(game, state, type="choose", option_id=right(state))
        summary = await game.render(state=state, user_context={})
        assert summary.perfect_score is False
        assert "You got 2 of 5 right first time, and worked out 1 more together." in summary.message
        assert game.score(state) == (2, 5)  # worked out is not counted as right first time

        # Loose questions (Today's puzzle): no scene, from the active questions.
        state = await game.create_initial_state(user_id="u", preferences={"question_count": 3})
        assert state["scene_id"] is None and len(state["question_ids"]) == 3
        assert all(not QUESTIONS_BY_ID[q].get("retired") for q in state["question_ids"])
        assert (await game.render(state=state, user_context={})).progress_text == "Question 1 of 3"

        # A game saved before scenes still loads and plays.
        old = {
            "level": "gentle",
            "question_ids": ["easy-eggs"],
            "option_orders": [["a", "b", "c"]],
            "current_index": 0,
            "responses": [],
        }
        old = await game.validate_state(old)
        old = await act(game, old, type="choose", option_id=QUESTIONS_BY_ID["easy-eggs"]["answer"])
        assert old["finished"] is True and old["responses"][0]["correct"] is True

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
        ("trivia", LONGEST_MISS + " The answer was {}. "),
        ("everyday_maths", LONGEST_MISS + " The answer is {}. "),
        ("odd_one_out", LONGEST_MISS + " The odd one out was {}. "),
        ("what_comes_next", LONGEST_MISS + " Next comes {}. "),
    ):
        for item in _json.loads((plugins / game / "content.json").read_text(encoding="utf-8")):
            if item.get("retired"):
                continue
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
        assert state["feedback_correct"] is True and state["feedback"].startswith(RIGHT_LEADS)
        wrong = next(o for o in state["option_orders"][1] if o != PUZZLES[[p["id"] for p in PUZZLES].index(state["puzzle_ids"][1])]["answer"])
        state = await act(game, state, type="choose", option_id=wrong)
        assert state["feedback_correct"] is False and state["feedback"].startswith(MISS_LEADS) and " Next comes " in state["feedback"]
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
    from backend.games.plugins.sort_it_out.game import (
        MAX_ITEMS,
        PER_GROUP_HARDER,
        THEMES,
        THEMES_BY_ID,
        SortItOutGame,
    )

    media = Path(__file__).resolve().parents[1] / "media" / "games"
    easy = [t for t in THEMES if t["level"] == "easy"]
    harder = [t for t in THEMES if t["level"] == "harder"]
    assert len(easy) >= 15 and len(harder) >= 6 and len(easy) + len(harder) == len(THEMES)
    for theme in THEMES:
        groups = {g["id"] for g in theme["groups"]}
        # Easy: two groups. Harder: three.
        assert len(groups) == (2 if theme["level"] == "easy" else 3), theme["id"]
        # More pictures than a game shows, so the next time round differs.
        assert len(theme["items"]) >= (12 if theme["level"] == "easy" else 10), theme["id"]
        assert len({i["id"] for i in theme["items"]}) == len(theme["items"]), theme["id"]
        for item in theme["items"]:
            assert item["group"] in groups and (media / item["image"]).is_file(), item["image"]
            assert item["says"].endswith(".") and len(LONGEST_MISS + " " + item["says"]) <= 125
        for group in groups:
            assert sum(i["group"] == group for i in theme["items"]) >= (3 if theme["level"] == "easy" else 2)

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
        assert state["feedback_correct"] is False and state["feedback"].startswith(MISS_LEADS) and state["feedback"].endswith(f" {second['says']}")
        with pytest.raises(ValueError):
            await act(game, state, type="choose", option_id="nonsense")
        while not state["finished"]:
            state = await act(game, state, type="skip")
        summary = await game.render(state=state, user_context={})
        assert summary.type == "summary" and summary.perfect_score is False

        # The theme is what a next game varies: an unseen one comes first.
        seen = [t["id"] for t in easy[:-1]]
        fresh = await game.create_initial_state(user_id="u", preferences={}, recently_seen=seen)
        assert fresh["theme_id"] == easy[-1]["id"] and fresh["level"] == "easy"
        assert game.seen_item_ids(fresh) == [easy[-1]["id"]]

        # Harder: three groups side by side, and pictures from each group.
        assert [level.id for level in game.definition.levels] == ["easy", "harder"]
        for _ in range(10):
            hard = await game.validate_state(
                await game.create_initial_state(user_id="u", preferences={"level": "harder"})
            )
            theme = THEMES_BY_ID[hard["theme_id"]]
            assert theme["level"] == "harder"
            groups_shown = [{i["id"]: i for i in theme["items"]}[i]["group"] for i in hard["item_ids"]]
            for group in theme["groups"]:
                members = sum(i["group"] == group["id"] for i in theme["items"])
                assert groups_shown.count(group["id"]) == min(PER_GROUP_HARDER, members)
        view = await game.render(state=hard, user_context={})
        assert len(view.options) == 3
        # Best scores are kept per level; a game saved before levels was easy.
        assert game.best_key(hard) == "harder" and game.best_key({"theme_id": easy[0]["id"]}) == "easy"
        with pytest.raises(ValueError):
            await game.create_initial_state(user_id="u", preferences={"level": "expert"})
        # A saved game whose level does not match its theme is refused.
        with pytest.raises(ValueError):
            await game.validate_state(dict(hard, level="easy"))

    asyncio.run(run())


def test_odd_one_out_levels():
    from backend.games.plugins.odd_one_out.game import ROUNDS, ROUNDS_BY_ID, OddOneOutGame

    media = Path(__file__).resolve().parents[1] / "media" / "games"
    harder = [r for r in ROUNDS if r["level"] == "harder"]
    assert len(harder) >= 15 and all(r["level"] in {"easy", "harder"} for r in ROUNDS)
    for round_ in harder:
        ids = [i["id"] for i in round_["items"]]
        assert len(set(ids)) == 4 and round_["answer"] in ids, round_["id"]
        assert all((media / i["image"]).is_file() for i in round_["items"]), round_["id"]

    async def run():
        game = OddOneOutGame()
        assert [level.id for level in game.definition.levels] == ["easy", "harder"]
        for level in ("easy", "harder"):
            state = await game.validate_state(
                await game.create_initial_state(user_id="u", preferences={"level": level})
            )
            assert state["level"] == level
            assert all(ROUNDS_BY_ID[r]["level"] == level for r in state["round_ids"])
            view = await game.render(state=state, user_context={})
            assert view.type == "image_choice" and len(view.options) == 4
            assert ("look closely" in view.message) is (level == "harder")
            assert game.best_key(state) == level
        # Default easy; a game saved before levels loads as easy.
        state = await game.create_initial_state(user_id="u", preferences={})
        assert state["level"] == "easy"
        old = {k: v for k, v in state.items() if k != "level"}
        assert (await game.validate_state(old))["level"] == "easy" and game.best_key(old) == "easy"
        with pytest.raises(ValueError):
            await game.validate_state(dict(state, level="harder"))

    asyncio.run(run())


def test_reactions_follow_the_speaking_style():
    from backend.games.core.reactions import (
        DEFAULT_STYLE,
        missed_answer,
        right_answer,
        run_of_right,
        style_of,
    )

    calm = {"speaking_style": "calm_gentle"}
    cheerful = {"speaking_style": "cheerful_encouraging"}
    practical = {"speaking_style": "clear_practical"}
    assert style_of({}) == style_of({"speaking_style": "unknown"}) == DEFAULT_STYLE

    for _ in range(30):
        # Calm and gentle never uses an exclamation mark, as its persona asks.
        assert "!" not in right_answer(calm, previous=None, run=5) + missed_answer(calm, previous=None)
        assert right_answer(cheerful, previous=None, run=1) in RIGHT["cheerful_encouraging"]
        # Never the same words twice running.
        first = right_answer(cheerful, previous=None, run=1)
        assert not right_answer(cheerful, previous=f"{first} Bees make honey.", run=1).startswith(first)
        miss = missed_answer(practical, previous=None)
        assert not missed_answer(practical, previous=miss, ).startswith(miss)
        # A miss is never "wrong", in any style.
        assert "wrong" not in (miss + missed_answer(cheerful, previous=None)).lower()

    # The third right answer in a row says so; the first two do not.
    assert "in a row" not in right_answer(cheerful, previous=None, run=2)
    assert right_answer(cheerful, previous=None, run=3).endswith("That’s three in a row!")
    assert right_answer(calm, previous=None, run=4).endswith("That’s four in a row.")
    assert right_answer(practical, previous=None, run=3).endswith("3 in a row.")
    assert run_of_right([{"correct": True}, {"correct": False}, {"correct": True}, {"correct": True}]) == 2
    assert run_of_right([{"solved": True}], key="solved") == 1


def test_games_react_in_the_assistants_style():
    from backend.games.plugins.everyday_maths.game import EverydayMathsGame, QUESTIONS_BY_ID

    async def run():
        game = EverydayMathsGame()
        state = await game.create_initial_state(user_id="u", preferences={})
        context = {"speaking_style": "clear_practical"}
        for _ in range(3):
            question = QUESTIONS_BY_ID[state["question_ids"][state["current_index"]]]
            state = await game.handle_action(
                state=state,
                action=GameAction(type="choose", option_id=question["answer"]),
                user_context=context,
            )
            assert state["feedback"].startswith(RIGHT["clear_practical"])
        assert "3 in a row." in state["feedback"]

    asyncio.run(run())


def test_daily_puzzle_is_the_same_all_day_and_new_the_next():
    from datetime import UTC, date, datetime, timedelta

    from backend.games.plugins.daily_puzzle import game as daily_module
    from backend.games.plugins.daily_puzzle.game import (
        ITEMS_A_DAY,
        KINDS,
        ORDER,
        DailyPuzzleGame,
        items_for,
        kind_for,
    )

    today = datetime.now(UTC).date()
    # Every game takes its turn, one a day, and each day's items are fixed.
    week = [today + timedelta(days=n) for n in range(len(ORDER))]
    assert {kind_for(day) for day in week} == set(KINDS)
    assert items_for(today) == items_for(today) and len(items_for(today)) == ITEMS_A_DAY
    assert items_for(today) != items_for(today + timedelta(days=len(ORDER)))

    def inner_items(state):
        inner = state["inner"]
        key = next(k for k in ("question_ids", "puzzle_ids", "round_ids", "word_ids") if k in inner)
        return sorted(inner[key])

    async def run():
        game = DailyPuzzleGame()
        # A week ahead, without the check that the date is near today.
        check_date = daily_module._today
        daily_module._today = lambda preferences: date.fromisoformat(preferences["date"])
        try:
            await play_week(game)
        finally:
            daily_module._today = check_date
        await play_today(game)

    async def play_week(game):
        for day in week:
            a = await game.validate_state(
                await game.create_initial_state(user_id="u1", preferences={"date": day.isoformat()})
            )
            b = await game.create_initial_state(user_id="u2", preferences={"date": day.isoformat()})
            # The same puzzle for everyone that day, from that day's game.
            assert a["game"] == kind_for(day) and inner_items(a) == inner_items(b) == sorted(items_for(day))
            view = await game.render(state=a, user_context={})
            assert view.title == "Today’s puzzle"

    async def play_today(game):
        # Played through: the day's game's own rules, then "come back tomorrow".
        state = await game.create_initial_state(user_id="u", preferences={"date": today.isoformat()})
        while not await game.is_complete(state):
            state = await game.handle_action(state=state, action=GameAction(type="skip"), user_context={})
        summary = await game.render(state=state, user_context={})
        assert summary.type == "summary" and summary.message.endswith("Come back tomorrow for a new puzzle.")

        # The app's date is trusted only within a day of the server's.
        with pytest.raises(ValueError):
            await game.create_initial_state(user_id="u", preferences={"date": "2001-01-01"})
        with pytest.raises(ValueError):
            await game.create_initial_state(user_id="u", preferences={"date": "tomorrow"})
        assert (await game.create_initial_state(user_id="u", preferences={}))["day"] == today.isoformat()
        with pytest.raises(ValueError):
            await game.validate_state(dict(state, game="unknown"))

    asyncio.run(run())


def test_noughts_and_crosses_plays_fair_and_kindly():
    import random as _random

    from backend.games.plugins.noughts_crosses.game import (
        ASSISTANT,
        PLAYER,
        NoughtsCrossesGame,
        assistant_move,
        winner,
    )

    # Thoughtful always takes a win it can see.
    board = [ASSISTANT, ASSISTANT, "", PLAYER, PLAYER, "", PLAYER, "", ""]
    assert assistant_move(board, "thoughtful", _random.Random(1)) == 2
    assert winner(["X", "X", "X", "", "O", "O", "", "", ""]) == ("X", (0, 1, 2))

    async def act(game, state, square, context=None):
        return await game.handle_action(
            state=state, action=GameAction(type="choose", option_id=str(square)), user_context=context or {}
        )

    async def run():
        game = NoughtsCrossesGame()
        state = await game.validate_state(await game.create_initial_state(user_id="u", preferences={}))
        view = await game.render(state=state, user_context={})
        assert view.type == "board" and view.board_columns == 3 and len(view.options) == 9
        assert view.options[4].description == "Centre: empty" and view.can_skip is False

        state = await act(game, state, 4)
        # The player's X, then the assistant's O, said in words.
        assert state["board"][4] == PLAYER and state["board"].count(ASSISTANT) == 1
        assert state["feedback"].startswith("I put my O in the ")
        taken = next(i for i, m in enumerate(state["board"]) if m == ASSISTANT)
        with pytest.raises(ValueError):
            await act(game, state, taken)
        view = await game.render(state=state, user_context={})
        assert view.options[4].disabled and view.options[taken].disabled

        # Played out against random squares, every game ends properly.
        for level in ("relaxed", "thoughtful"):
            for _ in range(30):
                state = await game.create_initial_state(user_id="u", preferences={"level": level})
                while not state["finished"]:
                    empty = [i for i, m in enumerate(state["board"]) if not m]
                    state = await act(game, state, _random.choice(empty), {"speaking_style": "calm_gentle"})
                assert state["result"] in {"win", "loss", "draw"} and "!" not in state["feedback"]
                summary = await game.render(state=state, user_context={})
                assert summary.type == "summary" and summary.perfect_score == (state["result"] == "win")
                if state["result"] != "draw":
                    assert len(state["line"]) == 3

        with pytest.raises(ValueError):
            await game.create_initial_state(user_id="u", preferences={"level": "unbeatable"})

        # Turns are taken to go first: after the player's game, the assistant
        # opens, says so, and the board is valid with O one ahead.
        first = await game.create_initial_state(user_id="u", preferences={})
        assert first["starter"] == PLAYER and first["feedback"] == "You go first this time."
        nxt = await game.validate_state(
            await game.create_initial_state(user_id="u", preferences={}, recently_seen=game.seen_item_ids(first))
        )
        assert nxt["starter"] == ASSISTANT and nxt["board"].count(ASSISTANT) == 1
        assert nxt["feedback"].startswith("I’ll go first this time.")
        after = await game.create_initial_state(user_id="u", preferences={}, recently_seen=game.seen_item_ids(nxt))
        assert after["starter"] == PLAYER
        # A game saved before turn-taking (no starter) is the player's.
        old = dict(first)
        old.pop("starter")
        assert (await game.validate_state(old))["starter"] == PLAYER

    asyncio.run(run())


def test_thoughtful_sets_up_two_threats_when_it_can():
    import random as _random

    from backend.games.plugins.noughts_crosses.game import _completing, _with, assistant_move

    # O top left and middle right, X top middle and bottom left: no win to
    # take and nothing to block, but O in the centre or the bottom right
    # makes two lines of two at once.
    board = ["O", "X", "", "", "", "O", "X", "", ""]
    assert not _completing(board, "O") and not _completing(board, "X")
    for seed in range(10):
        move = assistant_move(board, "thoughtful", _random.Random(seed))
        assert move in (4, 8) and len(_completing(_with(board, move, "O"), "O")) >= 2


def test_word_search_finds_words_by_first_and_last_letter():
    import random as _random

    from backend.games.plugins.word_search.game import LEVEL_RULES, THEMES, WordSearchGame, _count, build_grid

    for theme in THEMES:
        for level, rules in LEVEL_RULES.items():
            words = [w for w in theme["words"] if len(w) <= rules["size"]]
            assert len(words) >= rules["words"], (theme["id"], level)
            grid, placed = build_grid(_random.Random(3).sample(words, rules["words"]), level, _random.Random(3))
            # Each word can be read exactly once: no stray copy in the filler.
            assert all(_count(grid, rules["size"], p.word) == 1 for p in placed)

    async def act(game, state, **action):
        return await game.handle_action(state=state, action=GameAction(**action), user_context={})

    async def run():
        game = WordSearchGame()
        state = await game.validate_state(await game.create_initial_state(user_id="u", preferences={}))
        view = await game.render(state=state, user_context={})
        assert view.type == "board" and view.board_columns == 8 and len(view.options) == 64
        assert len(view.checklist) == 5 and view.can_hint and view.progress_text == "Found 0 of 5 words"

        first = state["words"][0]
        # Tapped last letter first: still found.
        state = await act(game, state, type="choose", option_id=str(first["cells"][-1]))
        assert state["first"] == first["cells"][-1]
        state = await act(game, state, type="choose", option_id=str(first["cells"][0]))
        assert first["word"] in state["found"] and state["feedback_correct"] is True
        assert state["feedback"].endswith(f"You found {first['word'].capitalize()}.")
        view = await game.render(state=state, user_context={})
        assert all(view.options[i].state == "matched" for i in first["cells"])
        assert view.checklist[0].state == "matched"

        # Not in a straight line: a gentle note, nothing found.
        state = await act(game, state, type="choose", option_id="0")
        state = await act(game, state, type="choose", option_id=str(1 * 8 + 2))
        assert "straight line" in state["feedback"] and state["first"] is None
        # Tapping the same letter twice changes your mind.
        state = await act(game, state, type="choose", option_id="5")
        state = await act(game, state, type="choose", option_id="5")
        assert state["first"] is None

        # A hint lights up a word's first letter.
        state = await act(game, state, type="hint")
        hinted = next(p for p in state["words"] if p["word"] == state["hinted"][0])
        view = await game.render(state=state, user_context={})
        assert view.options[hinted["cells"][0]].state == "hint"

        for placed in state["words"]:
            if placed["word"] not in state["found"]:
                state = await act(game, state, type="choose", option_id=str(placed["cells"][0]))
                state = await act(game, state, type="choose", option_id=str(placed["cells"][-1]))
        assert state["finished"]
        summary = await game.render(state=state, user_context={})
        # A hint was used, so no perfect-score celebration.
        assert summary.type == "summary" and summary.perfect_score is False and summary.board_columns == 8

        harder = await game.create_initial_state(user_id="u", preferences={"level": "harder"})
        assert len(harder["grid"]) == 100 and len(harder["words"]) == 7

    asyncio.run(run())


def test_quiz_topics_each_have_enough_questions():
    from backend.games.plugins.trivia.game import QUESTIONS_BY_ID, TOPICS, TriviaGame, topic_pool

    async def run():
        game = TriviaGame()
        assert [level.id for level in game.definition.levels] == [t[0] for t in TOPICS]
        assert game.definition.levels_prompt == "Choose a topic:"
        # Every topic has an icon on its button.
        assert all(level.icon for level in game.definition.levels)
        for topic_id, _, _, categories, _ in TOPICS:
            # Two games or more before a question comes back.
            assert len(topic_pool(topic_id)) >= 10, topic_id
            state = await game.create_initial_state(user_id="u", preferences={"topic": topic_id})
            assert state["topic"] == topic_id
            if categories:
                assert all(QUESTIONS_BY_ID[q]["category"] in categories for q in state["question_ids"])
        with pytest.raises(ValueError):
            await game.create_initial_state(user_id="u", preferences={"topic": "sport"})
        # A quiz saved before topics were added still loads, as a bit of everything.
        old = await game.create_initial_state(user_id="u", preferences={})
        old.pop("topic")
        assert (await game.validate_state(old))["topic"] == "mixed"

    asyncio.run(run())


def test_personal_bests_per_level_and_new_best_flag():
    from backend.games.plugins.everyday_maths.game import EverydayMathsGame, QUESTIONS_BY_ID

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        registry = GameRegistry()
        registry.register(EverydayMathsGame())
        service = GameService(repository=GameSessionRepository(), registry=registry)

        async with sessions() as session:
            async with session.begin():
                session.add(User(id="user"))

            async def play(level, right):
                """A game at ``level`` with the first ``right`` answers right."""
                record, _ = await service.start_game(
                    session=session,
                    game_id="everyday_maths",
                    user_id="user",
                    conversation_id=None,
                    preferences={"level": level, "question_count": 3},
                    user_context={},
                )
                state, view = record["state"], None
                for n in range(3):
                    question = QUESTIONS_BY_ID[state["question_ids"][n]]
                    # A miss is two wrong goes: the first brings a hint and another go.
                    picks = [question["answer"]] if n < right else [
                        o["id"] for o in question["options"] if o["id"] != question["answer"]
                    ]
                    for pick in picks:
                        record, view = await service.perform_action(
                            session=session,
                            session_id=record["id"],
                            user_id="user",
                            action=GameAction(type="choose", option_id=pick),
                            user_context={},
                        )
                    state = record["state"]
                return view

            # A first game is nothing to beat; a better one is a new best;
            # a tie or a worse one is not; another level is counted apart.
            assert (await play("gentle", 1)).personal_best is False
            assert (await play("gentle", 2)).personal_best is True
            assert (await play("gentle", 2)).personal_best is False
            assert (await play("gentle", 0)).personal_best is False
            assert (await play("harder", 1)).personal_best is False

            bests = await service.bests(session=session, user_id="user")
            assert {(b["key"], b["right"], b["total"]) for b in bests} == {("gentle", 2, 3), ("harder", 1, 3)}

            # A game stopped early has no score.
            record, _ = await service.start_game(
                session=session,
                game_id="everyday_maths",
                user_id="user",
                conversation_id=None,
                preferences={"level": "gentle", "question_count": 3},
                user_context={},
            )
            record, view = await service.perform_action(
                session=session, session_id=record["id"], user_id="user", action=GameAction(type="end"), user_context={}
            )
            assert view.personal_best is False and EverydayMathsGame().score(record["state"]) is None

    asyncio.run(run())


def test_sticker_albums_one_a_day_by_season():
    from datetime import UTC, date, datetime, timedelta

    from backend.games.core.collection import (
        ALBUM_SIZE,
        SEASONS,
        SUITS,
        album_stickers,
        build_albums,
        collection_view,
        is_southern,
        new_sticker_for,
        picture_path,
        season_of,
    )

    media = Path(__file__).resolve().parents[1] / "media" / "games"
    # Every picture in every pool exists, and each pool can fill an album.
    for season, info in SEASONS.items():
        assert len(set(info["pool"])) == len(info["pool"]) >= ALBUM_SIZE, season
        assert all((media / picture_path(name)).is_file() for name in info["pool"]), season
        # The same pick for everyone, and a different one the next year.
        assert album_stickers(season, 2026) == album_stickers(season, 2026)
        assert album_stickers(season, 2026) != album_stickers(season, 2027)
    assert set(SUITS) >= {"friendly_trivia", "sort_it_out", "daily_puzzle", "word_search"}

    # Calendar quarters; the other way round in the south.
    assert season_of(0, southern=False) == "winter" and season_of(0, southern=True) == "summer"
    assert season_of(3, southern=False) == "autumn"
    assert is_southern({"country": "other", "country_other": "au"})
    assert not is_southern({"country": "united_states"}) and not is_southern(None)

    def at(day, hour=10):
        return datetime(day.year, day.month, day.day, hour, tzinfo=UTC)

    start = date(2026, 10, 1)
    # Three games on the first day, then one a day: one sticker a day.
    finished = [("friendly_trivia", at(start, 9)), ("sort_it_out", at(start, 11)), ("odd_one_out", at(start, 15))]
    finished += [("sort_it_out", at(start + timedelta(days=n))) for n in range(1, 5)]
    albums = build_albums(finished, southern=False)
    autumn = albums[(2026, 3)]
    assert len(autumn) == 5 and len({name for name, _ in autumn}) == 5
    # The day's first game nudges the pick: the quiz, then Sort It Out's pictures.
    pick = album_stickers("autumn", 2026)
    assert autumn[0][0] in SUITS["friendly_trivia"] or not any(n in SUITS["friendly_trivia"] for n in pick)
    assert all(name in SUITS["sort_it_out"] for name, _ in autumn[1:]) or len(
        [n for n in pick if n in SUITS["sort_it_out"]]
    ) < 4

    # Finishing again on a day that already earned one: a note, no sticker.
    sticker, note = new_sticker_for(finished, southern=False, just_finished=at(start, 15))
    assert sticker is None and note.startswith("Today’s new sticker is already in your album")
    # The day's first finish: that day's sticker, with its season.
    sticker, note = new_sticker_for(finished, southern=False, just_finished=at(start + timedelta(days=4)))
    assert note is None and sticker.id == autumn[-1][0] and sticker.description.startswith("autumn|")

    # A full album earns no more, and says so.
    every_day = [("memory_lane", at(start + timedelta(days=n))) for n in range(40)]
    assert len(build_albums(every_day, southern=False)[(2026, 3)]) == ALBUM_SIZE
    sticker, note = new_sticker_for(every_day, southern=False, just_finished=at(start + timedelta(days=39)))
    assert sticker is None and "album is complete" in note

    # The page: this season's album, later quarters still to come, the anniversary after a year.
    view = collection_view(finished, southern=False, today=date(2026, 11, 24))
    assert view["current"] == "2026-q4" and view["albums"][0]["title"] == "Autumn harvest"
    assert view["albums"][0]["cover_url"].endswith(f"stickers/autumn/{autumn[0][0]}.svg")
    assert view["coming"] == [] and view["anniversary"] is None and view["has_any"]
    summer = collection_view(finished, southern=False, today=date(2027, 7, 2))
    assert [c["title"] for c in summer["coming"]] == ["Autumn harvest"]
    # Started on 1 October 2026: not a year yet in July, a year by October.
    assert summer["anniversary"] is None
    assert collection_view(finished, southern=False, today=date(2027, 10, 1))["anniversary"] is not None
    assert collection_view([], southern=False, today=date(2026, 11, 24))["has_any"] is False
    south = collection_view(finished, southern=True, today=date(2026, 11, 24))
    assert south["albums"][0]["title"] == "Spring garden"


def test_every_album_sticker_is_drawn_for_its_season():
    import re
    from datetime import UTC, date, datetime
    from pathlib import Path

    from backend.games.core.collection import SEASONS, collection_view, sticker_label, sticker_path

    media = Path(__file__).resolve().parents[1] / "media" / "games"
    for season, info in SEASONS.items():
        for name in info["pool"]:
            picture = media / sticker_path(name, season)
            # Drawn, named for the season, and still the game's picture underneath.
            assert picture.is_file(), (season, name)
            text = picture.read_text(encoding="utf-8")
            assert text.startswith("<svg") and 'id="stk-clip"' in text, (season, name)
            label = sticker_label(name, season)
            assert re.search(r'aria-label="([^"]+)"', text).group(1) == label, (season, name)
            assert label and label[0].isupper(), (season, name)
    assert sticker_label("camera", "spring") == "Camera with a spring flower"
    assert sticker_label("candle", "winter") == "Candle in the snow"
    assert sticker_label("cat", "winter") == "Cat in a scarf"
    assert sticker_label("tulip", "spring") == "Tulip"  # already the season

    # The album shows them: the seasonal picture and name, not the game's.
    view = collection_view(
        [("sort_it_out", datetime(2026, 11, 24, 15, tzinfo=UTC))], southern=False, today=date(2026, 11, 24)
    )
    sticker = view["albums"][0]["stickers"][0]
    assert sticker["image_url"].endswith(f"/games/stickers/autumn/{sticker['id']}.svg")
    assert sticker["label"] == sticker_label(sticker["id"], "autumn")


def test_a_sticker_day_is_the_players_own_day():
    from datetime import UTC, date, datetime

    from backend.games.core.collection import new_sticker_for, sticker_days, zone_named

    new_york = zone_named("America/New_York")
    assert zone_named(None) is UTC and zone_named("Not/AZone") is UTC and zone_named("x" * 100) is UTC
    # 2 pm and 9 pm in New York on 24 November: 19:00 and 02:00 (the 25th) in UTC.
    afternoon = datetime(2026, 11, 24, 19, tzinfo=UTC)
    evening = datetime(2026, 11, 25, 2, tzinfo=UTC)
    finished = [("sort_it_out", afternoon), ("odd_one_out", evening)]
    # By the server's clock these are two days; for the player, one.
    assert len(sticker_days(finished)) == 2
    assert sticker_days(finished, new_york) == [(date(2026, 11, 24), "sort_it_out")]
    sticker, note = new_sticker_for(finished, southern=False, just_finished=evening, zone=new_york)
    assert sticker is None and note.startswith("Today’s new sticker is already in your album")
    # And just after their midnight is a new day, though it is still the 25th in UTC.
    after_midnight = datetime(2026, 11, 25, 5, 30, tzinfo=UTC)
    sticker, _ = new_sticker_for(
        [*finished, ("memory_lane", after_midnight)], southern=False, just_finished=after_midnight, zone=new_york
    )
    assert sticker is not None and sticker.description.startswith("autumn|")


def test_finishing_a_game_brings_the_days_sticker():
    from backend.games.plugins.sort_it_out.game import SortItOutGame

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        registry = GameRegistry()
        registry.register(SortItOutGame())
        service = GameService(repository=GameSessionRepository(), registry=registry)
        async with sessions() as session:
            async with session.begin():
                session.add(User(id="user"))

            async def game(finish: bool):
                record, _ = await service.start_game(
                    session=session, game_id="sort_it_out", user_id="user",
                    conversation_id=None, preferences={}, user_context={},
                )
                if not finish:
                    _, view = await service.perform_action(
                        session=session, session_id=record["id"], user_id="user",
                        action=GameAction(type="end"), user_context={},
                    )
                    return view
                view = None
                while record["status"] != "completed":
                    record, view = await service.perform_action(
                        session=session, session_id=record["id"], user_id="user",
                        action=GameAction(type="skip"), user_context={},
                    )
                return view

            # Stopping early earns nothing and says nothing.
            stopped = await game(False)
            assert stopped.new_sticker is None and stopped.sticker_note is None
            # The day's first finished game brings a sticker; the next, a note.
            first = await game(True)
            assert first.new_sticker is not None and first.sticker_note is None
            second = await game(True)
            assert second.new_sticker is None and "come back tomorrow" in second.sticker_note.lower()
            view = await service.collection(session=session, user_id="user", southern=False)
            current = next(a for a in view["albums"] if a["id"] == view["current"])
            assert [s["id"] for s in current["stickers"]] == [first.new_sticker.id] and view["today_earned"]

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


def test_my_garden_grows_gently_and_never_wilts():
    from datetime import date, timedelta

    from backend.games.plugins.my_garden.game import STAGES, MyGardenGame, greenfly_day

    async def act(game, state, option):
        return await game.handle_action(
            state=state, action=GameAction(type="choose", option_id=option), user_context={}
        )

    async def run():
        game = MyGardenGame()
        assert game.definition.ongoing is True
        day = date(2026, 11, 1)
        state = await game.refresh_state(
            await game.create_initial_state(user_id="u", preferences={}), today=day
        )
        assert state["last_day"] == day.isoformat()
        # The garden opens on the seed packets; a sunflower is chosen.
        packets = await game.render(state=state, user_context={})
        assert packets.type == "image_choice" and packets.options[-1].id == "seed:surprise"
        state = await act(game, state, "seed:sunflower")
        assert state["kind"] == "sunflower" and "Its name is Sunny" in state["feedback"]
        view = await game.render(state=state, user_context={})
        assert view.ongoing and view.type == "choice" and view.image_url.endswith("stage-0.svg")
        assert [m.label for m in view.meters] == ["Water", "Sunlight", "Plant food"]
        assert [o.id for o in view.options] == ["water", "sun", "feed", "talk"]
        assert [o.label for o in view.options] == ["Water", "Give light", "Feed Sunny", "Talk to Sunny"]
        assert view.image_layers == []
        # Each action has its own small picture.
        media = Path(__file__).resolve().parents[1] / "media" / "games" / "my-garden" / "actions"
        for option in view.options:
            assert option.image_url.endswith(f"/actions/{option.id}.svg")
        for option_id in ("water", "sun", "feed", "wipe", "talk", "plant"):
            assert (media / f"{option_id}.svg").is_file()
        assert not (view.can_end or view.can_pause or view.can_skip)

        # Water and sunlight count once a day; growth is at most one step a day.
        state = await act(game, state, "water")
        assert state["water"] == 5 and state["growth"] == 1
        repeat = await act(game, state, "water")
        assert repeat["water"] == 5 and "had that today" in repeat["feedback"]
        state = await act(game, state, "sun")
        assert state["growth"] == 1
        # Talking is a warm extra: no need behind it, any time.
        talked = await act(game, state, "talk")
        assert "Sunny" in talked["feedback"] and {k: talked[k] for k in ("water", "sun", "food", "growth")} == {
            k: state[k] for k in ("water", "sun", "food", "growth")
        }
        # Plant food counts once a week.
        state = await act(game, state, "feed")
        assert state["food"] == 5 and state["fed_on"] == day.isoformat()
        again = await act(game, state, "feed")
        assert again["food"] == 5 and "lasts about a week" in again["feedback"]
        fed = await game.render(state=state, user_context={})
        assert fed.options[2].description == "Done this week"
        # Care already given is marked done (shown quieter); the rest is not.
        assert [o.state for o in fed.options[:3]] == ["done", "done", "done"]
        assert all(o.state is None for o in fed.options[3:])
        from backend.games.plugins.my_garden.game import STATUS_LINES

        # All done today: one of the warm "all done" lines, the same all day.
        assert fed.message.split("\n")[1] in [line.format(name="Sunny") for line in STATUS_LINES["done"]]
        assert (await game.render(state=state, user_context={})).message == fed.message
        # Opening it again the same day changes nothing.
        assert await game.refresh_state(state, today=day) == state

        # A week away: water and sunlight fall (never below 1), plant food a
        # step every three days, and growth is kept.
        away = await game.refresh_state(state, today=day + timedelta(days=7))
        assert (away["water"], away["sun"], away["food"]) == (1, 1, 3)
        assert away["growth"] == 1 and away["cared_today"] == [] and "missed you" in away["feedback"]
        # Plant food can be given again a week on.
        assert (await game.render(state=away, user_context={})).options[2].description == "Once a week"
        # One visit of care brings it back, and it grows again that day.
        for option in ("water", "sun"):
            away = await act(game, away, option)
        assert (away["water"], away["sun"]) == (3, 3) and away["growth"] == 2

        # Greenfly visit a seedling now and then: they hold growth back until
        # wiped away, and never harm it.
        seedling = dict(away, growth=3, water=5, sun=5, food=5, greenfly=False, ladybird_today=False)
        fly_day = next(
            day + timedelta(days=n) for n in range(8, 80) if greenfly_day(seedling["plant_number"], day + timedelta(days=n))
        )
        seedling["last_day"] = (fly_day - timedelta(days=1)).isoformat()
        flies = await game.refresh_state(seedling, today=fly_day)
        assert flies["greenfly"] is True
        view = await game.render(state=flies, user_context={})
        look = flies["greenfly_look"]
        assert 1 <= look <= 4 and view.image_layers[0].endswith(f"/greenfly-{look}.svg")
        assert "greenfly" in view.message
        assert "wipe" in [o.id for o in view.options] and "Greenfly" in view.image_alt
        held = await act(game, await act(game, flies, "water"), "sun")
        assert held["growth"] == 3  # Greenfly on the leaves: no growing yet.
        wiped = await act(game, held, "wipe")
        assert wiped["greenfly"] is False and wiped["growth"] == 4 and "clean again" in wiped["feedback"]
        with pytest.raises(ValueError):
            await act(game, wiped, "wipe")
        # Left alone, a ladybird eats them overnight.
        ladybird = await game.refresh_state(flies, today=fly_day + timedelta(days=1))
        assert ladybird["greenfly"] is False and ladybird["ladybird_today"] is True
        assert "ladybird" in ladybird["feedback"]
        # A little heart from it as the garden opens.
        assert ladybird["effects"] and ladybird["effects"][0].startswith("friend:")
        # Said to be a friend; the first time, why, and that nothing needs doing.
        assert "friendly ladybird" in ladybird["feedback"] and "gardener’s friend" in ladybird["feedback"]
        assert ladybird["met_ladybird"] is True
        visiting = await game.render(state=ladybird, user_context={})
        assert "Ladybirds help the garden" in visiting.message and "wipe" not in [o.id for o in visiting.options]
        # Later visits: just the friendly line.
        again = await game.refresh_state(dict(ladybird, greenfly=True), today=fly_day + timedelta(days=2))
        assert "friendly ladybird" in again["feedback"] and "gardener’s friend" not in again["feedback"]
        # It walks, rests or climbs, picked when it comes and kept all day.
        doing = ("walk", "rest", "climb")[ladybird["ladybird_look"] - 1]
        assert (await game.render(state=ladybird, user_context={})).image_layers[0].endswith(f"/ladybird-{doing}.svg")
        from backend.games.plugins.my_garden.game import ladybird_look

        assert {ladybird_look(0, day + timedelta(days=n)) for n in range(30)} == {1, 2, 3}
        media_dir = Path(__file__).resolve().parents[1] / "media" / "games" / "my-garden"
        assert all((media_dir / f"ladybird-{d}.svg").is_file() for d in ("walk", "rest", "climb"))

        # The garden starts empty, and says what will grow there.
        empty = await game.render(state=away, user_context={})
        # No greenhouse yet: one quiet line about it, until the first flower.
        assert empty.shelf == [] and empty.shelf_title is None and empty.shelf_scene is None
        assert empty.shelf_empty == "When Sunny flowers, you can pick it for your greenhouse."

        # Daily care for long enough: it buds in its flower's colour, then blooms.
        state, today = away, day + timedelta(days=7)
        bloomed = None
        while (await game.render(state=state, user_context={})).progress_done < len(STAGES) - 1:
            for option in (["wipe"] if state["greenfly"] else []) + ["water", "sun", "feed"]:
                state = await act(game, state, option)
                if "bloomed into" in (state["feedback"] or ""):
                    bloomed = state["feedback"]
            if (await game.render(state=state, user_context={})).progress_done == len(STAGES) - 2:
                assert (await game.render(state=state, user_context={})).image_url.endswith("bud-sunflower.svg")
            today += timedelta(days=1)
            state = await game.refresh_state(state, today=today)
        assert bloomed and "Sunny has bloomed into a sunflower!" in bloomed
        flowering = await game.render(state=state, user_context={})
        assert flowering.image_url.endswith("flower-sunflower.svg")
        assert flowering.message.startswith("Sunny the sunflower") and flowering.options[-1].id == "plant"

        # Picking it keeps it in the garden, named and dated; then the next seed is chosen.
        state = await act(game, state, "plant")
        assert state["growth"] == 0 and state["kind"] is None and "Which seed" in state["feedback"]
        # The first sunflower: its classic colour.
        assert state["garden"] == [
            {"name": "Sunny", "kind": "sunflower", "picked_on": today.isoformat(), "colour": None}
        ]
        view = await game.render(state=state, user_context={})
        assert view.type == "image_choice" and view.shelf_title == "Your greenhouse · 1 flower"
        assert view.shelf[0].caption == f"{today.day} {today.strftime('%b')}"
        # The first flower reveals the greenhouse.
        assert state["feedback"].startswith("Your greenhouse is ready! Sunny is the first flower in it.")
        assert view.shelf_scene.endswith(".svg") and "/greenhouse-" in view.shelf_scene
        assert [(f.label, f.image_url.rsplit("/", 1)[1]) for f in view.shelf] == [("Sunny", "flower-sunflower.svg")]
        assert view.shelf[0].description == f"A sunflower, picked {today.day} {today.strftime('%B')}"
        with pytest.raises(ValueError):
            await act(game, state, "plant")
        with pytest.raises(ValueError):
            await act(game, state, "water")  # Choose a seed first.
        assert await game.is_complete(state) is False

        # A garden saved with the old "happiness" need still opens.
        old = dict(state, happiness=4, cared_today=["water", "talk"])
        old.pop("food")
        reopened = await game.validate_state(old)
        assert "happiness" not in reopened and reopened["food"] == 3 and reopened["cared_today"] == ["water"]

    asyncio.run(run())


def test_my_garden_each_seed_is_its_own_flower_and_old_counts_carry_over():
    from pathlib import Path as _Path

    from backend.games.plugins.my_garden.game import PLANTS, MyGardenGame

    media = _Path(__file__).resolve().parents[1] / "media" / "games" / "my-garden"
    for _, kind, _, _ in PLANTS:
        assert (media / f"bud-{kind}.svg").is_file() and (media / f"flower-{kind}.svg").is_file()
    assert (media / "surprise.svg").is_file()

    async def act(game, state, option):
        return await game.handle_action(
            state=state, action=GameAction(type="choose", option_id=option), user_context={}
        )

    async def run():
        game = MyGardenGame()
        base = await game.create_initial_state(user_id="u", preferences={})
        packets = await game.render(state=base, user_context={})
        assert [o.label for o in packets.options] == [
            "Sunflower", "Red poppy", "Daisy", "Rose", "Bluebells", "Marigold", "Surprise me"
        ]
        assert all(o.image_url for o in packets.options) and packets.shelf_empty
        # Each packet shows a close-up of its bloom, and the picture is there.
        for o in packets.options:
            assert (media / o.image_url.rsplit("/", 1)[-1]).is_file()
        assert packets.options[0].image_url.endswith("/packet-sunflower.svg")
        # A chosen seed: Daisy becomes a daisy.
        daisy = await act(game, base, "seed:daisy")
        flowering = await game.render(state=dict(daisy, growth=7), user_context={})
        assert flowering.image_url.endswith("flower-daisy.svg") and flowering.message.startswith("Daisy the daisy")
        with pytest.raises(ValueError):
            await act(game, daisy, "seed:rose")  # One seed at a time.
        with pytest.raises(ValueError):
            await act(game, base, "seed:cactus")

        # "Surprise me": a mystery seed called Pip, a flower not grown yet.
        grown = [{"name": n, "kind": k} for n, k, _, _ in PLANTS[:5]]  # All but the marigold.
        surprise = await act(game, dict(base, garden=grown), "seed:surprise")
        assert surprise["mystery"] is True and surprise["kind"] == "marigold"
        assert "mystery seed" in surprise["feedback"] and "Pip" in surprise["feedback"]
        growing = await game.render(state=dict(surprise, growth=3), user_context={})
        assert growing.message.startswith("Pip the seedling")  # Still a secret.
        assert "Feed Pip" in [o.label for o in growing.options]
        bloomed = await game.render(state=dict(surprise, growth=7), user_context={})
        assert bloomed.message.startswith("Pip the marigold")
        for _ in range(10):  # With nothing grown yet, any of the six.
            assert (await act(game, base, "seed:surprise"))["kind"] in {p[1] for p in PLANTS}

        # Flowering bluebells have their own greenfly, on their own leaves.
        bluebells = await act(game, base, "seed:bluebell")
        flies = await game.render(state=dict(bluebells, growth=7, greenfly=True, greenfly_look=3), user_context={})
        assert flies.image_layers[0].endswith("/greenfly-bluebell-3.svg")
        budding = await game.render(state=dict(bluebells, growth=5, greenfly=True, greenfly_look=3), user_context={})
        assert budding.image_layers[0].endswith("/greenfly-3.svg")
        # Four drawn arrangements of each, so they are not on every leaf every time.
        for look in range(1, 5):
            assert (media / f"greenfly-{look}.svg").is_file() and (media / f"greenfly-bluebell-{look}.svg").is_file()
        from datetime import date, timedelta

        from backend.games.plugins.my_garden.game import greenfly_look

        looks = {greenfly_look(0, date(2026, 12, 1) + timedelta(days=n)) for n in range(40)}
        assert looks == {1, 2, 3, 4}

        # A garden saved when seeds came in order: the third plant was Daisy.
        ordered = dict(base, plant_number=2, growth=2)
        ordered.pop("kind")
        assert (await game.validate_state(ordered))["kind"] == "daisy"
        # A garden saved when it kept only a count: that many flowers, undated, newest first.
        old = dict(base, plant_number=2)
        old.pop("garden")
        old.pop("kind")
        old["flowers_grown"] = 2
        state = await game.validate_state(old)
        assert [f["name"] for f in state["garden"]] == ["Sunny", "Poppy"]
        view = await game.render(state=state, user_context={})
        # Oldest first: potted along the shelves in order; undated, no label date.
        assert [f.label for f in view.shelf] == ["Sunny", "Poppy"]
        assert view.shelf[1].description == "A red poppy" and view.shelf[1].caption is None

        # The ninth flower fills a greenhouse's eight places: a new one is built.
        eight = [{"name": "Sunny", "kind": "sunflower", "picked_on": "2026-11-01"}] * 8
        full = dict(base, kind="daisy", growth=7, garden=eight, last_day="2026-12-01")
        ninth = await act(game, full, "plant")
        assert len(ninth["garden"]) == 9 and "a new one has been built" in ninth["feedback"]
        tenth = await act(game, dict(full, garden=eight + [eight[0]]), "plant")
        assert "a new one" not in tenth["feedback"]

    asyncio.run(run())


def test_my_garden_packed_soil_and_effects():
    from datetime import date, timedelta

    from backend.games.plugins.my_garden.game import MyGardenGame, packed_day

    async def act(game, state, option):
        return await game.handle_action(
            state=state, action=GameAction(type="choose", option_id=option), user_context={}
        )

    async def run():
        game = MyGardenGame()
        day = date(2026, 12, 1)
        state = await game.refresh_state(await game.create_initial_state(user_id="u", preferences={}), today=day)
        state = await act(game, state, "seed:poppy")

        # Each move says which effect to play, with a new key each time.
        watered = await act(game, state, "water")
        assert watered["effects"] == ["water", "grow"] and watered["effect_key"] == state["effect_key"] + 1
        talked = await act(game, watered, "talk")
        assert talked["effects"] == ["talk"] and talked["effect_key"] == watered["effect_key"] + 1
        view = await game.render(state=talked, user_context={})
        assert view.effects == ["talk"] and view.effect_key == talked["effect_key"]
        # Asking for water again changes nothing, and plays nothing new.
        again = await act(game, talked, "water")
        assert again["effect_key"] == talked["effect_key"]
        # Blooming: petals in the flower's colour.
        budding = dict(talked, growth=6, grown_today=False, cared_today=[], water=5, sun=5, food=5)
        bloomed = await act(game, budding, "sun")
        assert bloomed["effects"] == ["sun", "bloom:#d63c3c"]
        # A new day plays nothing.
        assert (await game.refresh_state(bloomed, today=day + timedelta(days=1)))["effects"] == []

        # The soil packs down now and then: a small job, shown on the soil.
        sprout = dict(talked, growth=2, packed=False, greenfly=False, ladybird_today=False)
        packed_on = next(
            day + timedelta(days=n) for n in range(2, 120)
            if packed_day(sprout["plant_number"], day + timedelta(days=n))
        )
        sprout["last_day"] = (packed_on - timedelta(days=1)).isoformat()
        packed = await game.refresh_state(sprout, today=packed_on)
        if packed["greenfly"]:  # Never both on one day.
            assert packed["packed"] is False
            return
        assert packed["packed"] is True
        view = await game.render(state=packed, user_context={})
        # Said as the garden opens (the status line puts its needs first).
        assert view.image_layers[0].endswith("/packed-soil.svg") and "packed down" in packed["feedback"]
        cared = await game.render(state=dict(packed, water=5, sun=5, food=5), user_context={})
        from backend.games.plugins.my_garden.game import STATUS_LINES

        name = packed["kind"] and "Poppy"
        assert cared.message.split("\n")[1] in [line.format(name=name) for line in STATUS_LINES["packed"]]
        # Each need has its colour, and a low one says so gently.
        meters = {m.label: m for m in view.meters}
        assert [m.colour for m in view.meters] == ["water", "sun", "food"]
        assert all(m.low == (m.value < (2 if m.label == "Plant food" else 3)) for m in view.meters)
        assert not any(m.low for m in cared.meters) and meters["Water"].max == 5
        # Each with the picture of the button that fills it, and a word.
        assert [m.icon_url.rsplit("/", 1)[-1] for m in view.meters] == ["water.svg", "sun.svg", "feed.svg"]
        assert all(m.word for m in view.meters)
        from backend.games.plugins.my_garden.game import meter_word

        # One word per level, read against what the plant needs to grow.
        assert [meter_word(v, 3) for v in (5, 4, 3, 2, 1)] == [
            "Plenty", "Good", "Just enough", "A little low", "Needs some"
        ]
        assert [meter_word(v, 2) for v in (5, 4, 3, 2, 1)] == [
            "Plenty", "Good", "Good", "Just enough", "A little low"
        ]
        # Low exactly when the word says it is short.
        for m in view.meters:
            assert m.low == (m.word in {"A little low", "Needs some"})
        assert "loosen" in [o.id for o in view.options]
        assert view.options[[o.id for o in view.options].index("loosen")].image_url.endswith("/actions/loosen.svg")
        # It never holds back growing.
        grown = await act(game, dict(packed, water=5, sun=5, food=5), "water")
        assert grown["growth"] == packed["growth"] + 1 and grown["packed"] is True
        # Loosening clears it, with its own effect.
        loose = await act(game, grown, "loosen")
        assert loose["packed"] is False and "roots can breathe" in loose["feedback"]
        assert loose["effects"] == ["loosen"]
        with pytest.raises(ValueError):
            await act(game, loose, "loosen")

    asyncio.run(run())


def test_my_garden_windowsill_follows_the_time_of_day(monkeypatch):
    from datetime import date

    from backend.games.plugins.my_garden import game as garden
    from backend.games.plugins.my_garden.game import MyGardenGame, time_of_day

    assert [time_of_day(h) for h in (4, 5, 9, 10, 16, 17, 20, 21, 23, 0)] == [
        "night", "morning", "morning", "day", "day", "evening", "evening", "night", "night", "night",
    ]
    media = Path(__file__).resolve().parents[1] / "media" / "games" / "my-garden"
    for when in ("morning", "day", "evening", "night"):
        assert (media / f"wide-{when}.svg").is_file()

    async def run():
        game = MyGardenGame()
        state = await game.refresh_state(await game.create_initial_state(user_id="u", preferences={}), today=date(2026, 12, 1))
        state = await game.handle_action(state=state, action=GameAction(type="choose", option_id="seed:daisy"), user_context={})

        monkeypatch.setattr(garden, "player_hour", lambda user_context: 22)
        night = await game.render(state=state, user_context={})
        # The plant on its own, standing on the windowsill at night.
        assert night.image_url.endswith("/plain/stage-0.svg") and (media / "plain" / "stage-0.svg").is_file()
        assert night.image_backdrop.endswith("/wide-night.svg") and "moon and stars" in night.image_alt
        lamp = await game.handle_action(state=state, action=GameAction(type="choose", option_id="sun"), user_context={})
        assert "switched on the lamp" in lamp["feedback"]

        monkeypatch.setattr(garden, "player_hour", lambda user_context: 11)
        day = await game.render(state=state, user_context={})
        assert day.image_backdrop.endswith("/wide-day.svg")
        sunny = await game.handle_action(state=state, action=GameAction(type="choose", option_id="sun"), user_context={})
        assert "sunshine" in sunny["feedback"]

    asyncio.run(run())


def test_ongoing_games_reopen_the_same_save():
    from backend.games.plugins.my_garden.game import MyGardenGame

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        registry = GameRegistry()
        registry.register(MyGardenGame())
        service = GameService(repository=GameSessionRepository(), registry=registry)

        async with sessions() as session:
            async with session.begin():
                session.add(User(id="user"))

            async def open_garden(time_zone=None):
                return await service.start_game(
                    session=session,
                    game_id="my_garden",
                    user_id="user",
                    conversation_id=None,
                    preferences={},
                    user_context={"time_zone": time_zone},
                )

            first, view = await open_garden()
            assert view.ongoing is True and view.type == "image_choice"  # The seed packets.
            await service.perform_action(
                session=session,
                session_id=first["id"],
                user_id="user",
                action=GameAction(type="choose", option_id="seed:poppy"),
                user_context={},
            )
            watered, _ = await service.perform_action(
                session=session,
                session_id=first["id"],
                user_id="user",
                action=GameAction(type="choose", option_id="water"),
                user_context={},
            )
            assert watered["status"] == "active" and watered["state"]["water"] == 5
            again, _ = await open_garden(time_zone="Pacific/Auckland")
            # The same save, with the care given kept.
            assert again["id"] == first["id"] and again["state"]["water"] >= 4
            # It cannot be ended.
            with pytest.raises(HTTPException) as error:
                await service.perform_action(
                    session=session,
                    session_id=first["id"],
                    user_id="user",
                    action=GameAction(type="end"),
                    user_context={},
                )
            assert error.value.status_code == 409

    asyncio.run(run())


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
        assert view.feedback.startswith(RIGHT_LEADS) and view.feedback_correct is True
        assert view.message == second["question"]

        # Wrong: says plainly what the answer was.
        wrong = next(o["id"] for o in second["options"] if o["id"] != second["answer"])
        right_label = next(o["label"] for o in second["options"] if o["id"] == second["answer"])
        state = await game.handle_action(state=state, action=GameAction(type="choose", option_id=wrong), user_context={})
        view = await game.render(state=state, user_context={})
        assert view.feedback.startswith(MISS_LEADS) and f" The answer was {right_label}." in view.feedback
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


def test_my_garden_flowers_sometimes_bloom_in_another_colour():
    from datetime import date

    from backend.games.plugins.my_garden.game import (
        COLOURS, PLANTS, STAGES, GardenState, MyGardenGame, bloom_colour,
    )

    media = Path(__file__).resolve().parents[1] / "media" / "games" / "my-garden"
    for kind, colours in COLOURS.items():
        for colour, *_ in colours:
            for folder in (media, media / "plain"):
                assert (folder / f"bud-{kind}-{colour}.svg").is_file()
                assert (folder / f"flower-{kind}-{colour}.svg").is_file()

    # A kind's first bloom is always its classic colour; later ones are
    # sometimes another, the same answer each time.
    assert all(bloom_colour(n, "rose", False) is None for n in range(50))
    later = [bloom_colour(n, "rose", True) for n in range(200)]
    assert later == [bloom_colour(n, "rose", True) for n in range(200)]
    assert {None, "white", "yellow"} == set(later)
    assert 0.3 < later.count(None) / len(later) < 0.7

    async def act(game, state, option):
        return await game.handle_action(
            state=state, action=GameAction(type="choose", option_id=option), user_context={}
        )

    async def run():
        game = MyGardenGame()
        rose_picked = {"name": "Rosie", "kind": "rose", "picked_on": "2026-11-02"}
        number = next(n for n in range(1, 200) if bloom_colour(n, "rose", True) == "white")
        base = GardenState(kind=None, plant_number=number, garden=[rose_picked]).model_dump()

        # The first rose ever is the classic colour.
        first = await act(game, dict(base, garden=[]), "seed:rose")
        assert first["colour"] is None
        # A second one, here white: the bud already shows it.
        state = await act(game, base, "seed:rose")
        assert state["colour"] == "white"
        bud = await game.render(state=dict(state, growth=STAGES[3][1]), user_context={})
        assert bud.image_url.endswith("/plain/bud-rose-white.svg")
        # It blooms white, and says so.
        ready = dict(state, growth=STAGES[4][1] - 1, water=5, sun=5, food=5, last_day=date(2026, 11, 20).isoformat())
        bloomed = await act(game, ready, "water")
        assert "bloomed into a white rose! A new colour this time." in bloomed["feedback"]
        assert "bloom:#fdf8ee" in bloomed["effects"]
        view = await game.render(state=bloomed, user_context={})
        assert view.image_url.endswith("/plain/flower-rose-white.svg")
        assert view.message.startswith("Rosie the white rose") and "a white rose" in view.image_alt

        # Picked, it keeps its colour in the greenhouse; the classic one is unchanged.
        picked = await act(game, bloomed, "plant")
        assert picked["garden"][-1]["colour"] == "white" and picked["colour"] is None
        shelf = (await game.render(state=picked, user_context={})).shelf
        assert shelf[0].image_url.endswith("/plain/flower-rose.svg") and shelf[0].description.startswith("A rose,")
        assert shelf[1].image_url.endswith("/plain/flower-rose-white.svg")
        assert shelf[1].description.startswith("A white rose, picked")

        # Gardens saved before colours open as before; a made-up colour is refused.
        assert GardenState.model_validate(dict(base)).colour is None
        with pytest.raises(ValueError):
            await game.validate_state(dict(base, garden=[dict(rose_picked, colour="green")]))
        with pytest.raises(ValueError):
            await game.validate_state(dict(state, colour="green"))
        # Every kind has at least one other colour.
        assert set(COLOURS) == {p[1] for p in PLANTS}

    asyncio.run(run())


def test_my_garden_greets_by_the_players_time_of_day():
    from datetime import date

    from backend.games.plugins.my_garden.game import GardenState, MyGardenGame, hello

    assert [hello(h) for h in (None, 4, 5, 11, 12, 17, 18, 22, 23)] == [
        "Hello", "Hello", "Good morning", "Good morning", "Good afternoon",
        "Good afternoon", "Good evening", "Good evening", "Hello",
    ]

    async def run():
        game = MyGardenGame()
        state = GardenState(kind="daisy", last_day="2026-11-25").model_dump()
        # The next day, opened late at night: never "Good morning".
        night = await game.refresh_state(state, today=date(2026, 11, 26), hour=23)
        assert night["feedback"].startswith("Hello! A new day in the garden with Daisy.")
        evening = await game.refresh_state(state, today=date(2026, 11, 26), hour=20)
        assert evening["feedback"].startswith("Good evening!")
        morning = await game.refresh_state(state, today=date(2026, 11, 26), hour=8)
        assert morning["feedback"].startswith("Good morning!")
        # Without the player's clock, a plain hello.
        unknown = await game.refresh_state(state, today=date(2026, 11, 26))
        assert unknown["feedback"].startswith("Hello!")

    asyncio.run(run())
