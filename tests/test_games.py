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
        assert mismatch_view.options[-1].id == "continue"

        state = await game.handle_action(
            state=state,
            action=GameAction(type="choose", option_id="continue"),
            user_context={},
        )
        assert state["selected_card_ids"] == []

        matching_card = next(
            card
            for card in state["cards"]
            if (
                card["pair_id"] == first_card["pair_id"]
                and card["id"] != first_card["id"]
            )
        )
        state = await game.handle_action(
            state=state,
            action=GameAction(type="choose", option_id=first_card["id"]),
            user_context={},
        )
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
        assert registry.contains("picture_matching")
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
