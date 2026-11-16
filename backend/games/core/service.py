from typing import Any

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from .models import GameAction, GameStatus, GameView
from .registry import GameRegistry, game_registry
from .repository import GameSessionRepository
from .variety import RECENT_GAME_LOOKBACK


class GameService:
    def __init__(
        self,
        *,
        repository: GameSessionRepository,
        registry: GameRegistry = game_registry,
    ) -> None:
        self.repository = repository
        self.registry = registry

    def list_games(self):
        return [game.definition for game in self.registry.list_enabled()]

    async def start_game(
        self,
        *,
        session: AsyncSession,
        game_id: str,
        user_id: str,
        conversation_id: str | None,
        preferences: dict[str, Any],
        user_context: dict[str, Any],
    ) -> tuple[dict[str, Any], GameView]:
        game = self._get_enabled_game(game_id)
        # One transaction: what this player has seen is read, and the new
        # game saved, together (a read outside it would start its own).
        async with session.begin():
            recently_seen = await self._recently_seen(session=session, game=game, user_id=user_id)
            try:
                state = await game.create_initial_state(
                    user_id=user_id,
                    preferences=preferences,
                    recently_seen=recently_seen,
                )
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            state = await game.validate_state(state)
            record = await self.repository.create(
                session=session,
                user_id=user_id,
                conversation_id=conversation_id,
                game_id=game_id,
                game_version=game.definition.version,
                state=state,
            )
        view = await game.render(state=state, user_context=user_context)
        return record, view

    async def _recently_seen(self, *, session: AsyncSession, game, user_id: str) -> list[str]:
        """Item ids this player's latest games of this kind showed, most
        recent first. A saved game that no longer reads is passed over: it
        must not stop a new game starting."""
        states = await self.repository.recent_states(
            session=session,
            user_id=user_id,
            game_id=game.definition.id,
            limit=RECENT_GAME_LOOKBACK,
        )
        seen: list[str] = []
        for state in states:
            try:
                seen.extend(game.seen_item_ids(state))
            except (ValueError, KeyError, TypeError):
                continue
        return seen

    async def get_session(
        self,
        *,
        session: AsyncSession,
        session_id: str,
        user_id: str,
        user_context: dict[str, Any],
    ) -> tuple[dict[str, Any], GameView]:
        async with session.begin():
            record = await self.repository.get(
                session=session,
                session_id=session_id,
                user_id=user_id,
            )
        if record is None:
            raise HTTPException(status_code=404, detail="Game session not found.")
        game = self._get_registered_game(record["game_id"])
        state = await self._migrate_and_validate(game, record)
        view = await game.render(state=state, user_context=user_context)
        return record, view

    async def is_low_risk_text(
        self,
        *,
        session: AsyncSession,
        session_id: str,
        user_id: str,
        text: str,
    ) -> bool:
        """Ask the session's game whether `text` needs only rule-based safety checks.

        Any doubt (unknown session, finished game, invalid state) answers False,
        so the caller falls back to the full check.
        """
        async with session.begin():
            record = await self.repository.get(
                session=session,
                session_id=session_id,
                user_id=user_id,
            )
        if record is None or record["status"] != "active":
            return False
        try:
            game = self._get_registered_game(record["game_id"])
            state = await self._migrate_and_validate(game, record)
            return await game.is_low_risk_text(state=state, text=text)
        except (HTTPException, ValueError):
            return False

    async def perform_action(
        self,
        *,
        session: AsyncSession,
        session_id: str,
        user_id: str,
        action: GameAction,
        user_context: dict[str, Any],
    ) -> tuple[dict[str, Any], GameView]:
        async with session.begin():
            record = await self.repository.get_record_for_update(
                session=session,
                session_id=session_id,
                user_id=user_id,
            )
            if record is None:
                raise HTTPException(
                    status_code=404,
                    detail="Game session not found.",
                )

            game = self._get_registered_game(record.game_id)
            if record.status in {"completed", "cancelled"}:
                raise HTTPException(
                    status_code=409,
                    detail="This game session is already finished.",
                )
            if action.type == "resume" and record.status != "paused":
                raise HTTPException(
                    status_code=409,
                    detail="Only paused game sessions can be resumed.",
                )
            if action.type == "pause" and record.status != "active":
                raise HTTPException(
                    status_code=409,
                    detail="Only active game sessions can be paused.",
                )
            if record.status == "paused" and action.type not in {
                "resume",
                "end",
            }:
                raise HTTPException(
                    status_code=409,
                    detail="Resume the game before sending an action.",
                )

            game_state = dict(record.state)
            if record.game_version < game.definition.version:
                game_state = await game.migrate_state(
                    state=game_state,
                    from_version=record.game_version,
                )
            elif record.game_version > game.definition.version:
                raise HTTPException(
                    status_code=409,
                    detail="This game session was created by a newer game version.",
                )
            game_state = await game.validate_state(game_state)

            if action.type == "pause":
                updated_state = game_state
                status: GameStatus = "paused"
            elif action.type == "resume":
                updated_state = game_state
                status = "active"
            elif action.type == "end":
                updated_state = await game.handle_action(
                    state=game_state,
                    action=action,
                    user_context=user_context,
                )
                status = "cancelled"
            else:
                try:
                    updated_state = await game.handle_action(
                        state=game_state,
                        action=action,
                        user_context=user_context,
                    )
                except ValueError as exc:
                    raise HTTPException(
                        status_code=422,
                        detail=str(exc),
                    ) from exc
                status = (
                    "completed"
                    if await game.is_complete(updated_state)
                    else "active"
                )

            updated_state = await game.validate_state(updated_state)
            saved = await self.repository.update(
                session=session,
                record=record,
                state=updated_state,
                status=status,
                game_version=game.definition.version,
            )

        view = await game.render(
            state=updated_state,
            user_context=user_context,
        )
        return saved, view

    def _get_enabled_game(self, game_id: str):
        game = self._get_registered_game(game_id)
        if not game.definition.enabled:
            raise HTTPException(status_code=404, detail="Game is not available.")
        return game

    def _get_registered_game(self, game_id: str):
        try:
            game = self.registry.get(game_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Game not found.") from exc
        return game

    async def _migrate_and_validate(
        self,
        game,
        record: dict[str, Any],
    ) -> dict[str, Any]:
        state = record["state"]
        if record["game_version"] > game.definition.version:
            raise HTTPException(
                status_code=409,
                detail="This game session was created by a newer game version.",
            )
        if record["game_version"] < game.definition.version:
            state = await game.migrate_state(
                state=state,
                from_version=record["game_version"],
            )
        return await game.validate_state(state)