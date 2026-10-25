import asyncio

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
        async def check_user_input(self, *, text):
            assert text == "I feel unwell."
            return SafetyAssessment(
                level=SafetyLevel.CAUTION,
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
