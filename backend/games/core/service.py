from datetime import date, datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from .models import GameAction, GameStatus, GameView
from .registry import GameRegistry, game_registry
from .repository import GameSessionRepository
from .collection import collection_view, new_sticker_for, zone_named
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
        if game.definition.ongoing:
            return await self._open_ongoing(
                session=session,
                game=game,
                user_id=user_id,
                conversation_id=conversation_id,
                preferences=preferences,
                user_context=user_context,
            )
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

    @staticmethod
    def _today(user_context: dict[str, Any]) -> date:
        """The player's own date (their browser's time zone; UTC without one):
        an ongoing game's day turns over at their midnight."""
        return datetime.now(zone_named(user_context.get("time_zone"))).date()

    @staticmethod
    def _hour(user_context: dict[str, Any]) -> int | None:
        """The hour on the player's own clock; None without their time zone
        (then nothing is said that depends on it)."""
        zone = user_context.get("time_zone")
        return datetime.now(zone_named(zone)).hour if zone else None

    async def _open_ongoing(
        self,
        *,
        session: AsyncSession,
        game,
        user_id: str,
        conversation_id: str | None,
        preferences: dict[str, Any],
        user_context: dict[str, Any],
    ) -> tuple[dict[str, Any], GameView]:
        """An ongoing game's one save, caught up to today; made the first time."""
        today, hour = self._today(user_context), self._hour(user_context)
        async with session.begin():
            record = await self.repository.open_record_for_update(
                session=session, user_id=user_id, game_id=game.definition.id
            )
            if record is None:
                try:
                    state = await game.create_initial_state(user_id=user_id, preferences=preferences)
                except ValueError as exc:
                    raise HTTPException(status_code=422, detail=str(exc)) from exc
                state = await game.validate_state(await game.refresh_state(state, today=today, hour=hour))
                saved = await self.repository.create(
                    session=session,
                    user_id=user_id,
                    conversation_id=conversation_id,
                    game_id=game.definition.id,
                    game_version=game.definition.version,
                    state=state,
                )
            else:
                state = await self._migrated_state(game, record)
                state = await game.validate_state(await game.refresh_state(state, today=today, hour=hour))
                saved = await self.repository.update(
                    session=session,
                    record=record,
                    state=state,
                    status="active",
                    game_version=game.definition.version,
                )
        view = await game.render(state=state, user_context=user_context)
        view.ongoing = True
        return saved, view

    async def _migrated_state(self, game, record) -> dict[str, Any]:
        """A saved record's state, brought up to the game's version and checked."""
        state = dict(record.state)
        if record.game_version < game.definition.version:
            state = await game.migrate_state(state=state, from_version=record.game_version)
        elif record.game_version > game.definition.version:
            raise HTTPException(
                status_code=409,
                detail="This game session was created by a newer game version.",
            )
        return await game.validate_state(state)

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
        if game.definition.ongoing:
            # Shown caught up to today; saved so at the next move.
            state = await game.refresh_state(state, today=self._today(user_context), hour=self._hour(user_context))
        view = await game.render(state=state, user_context=user_context)
        view.ongoing = game.definition.ongoing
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
            if game.definition.ongoing:
                # Never finished: leaving is "Done for today", not ending it.
                if action.type == "end":
                    raise HTTPException(status_code=409, detail="This game does not end; come back any time.")
                game_state = await game.validate_state(
                    await game.refresh_state(game_state, today=self._today(user_context), hour=self._hour(user_context))
                )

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
            best, new_sticker, sticker_note = False, None, None
            if status == "completed":
                best = await self._is_new_best(
                    session=session, game=game, user_id=user_id, record_id=saved["id"], state=updated_state
                )
                # This game is saved as finished already, so it is counted.
                finished = await self.repository.finished_games(session=session, user_id=user_id)
                new_sticker, sticker_note = new_sticker_for(
                    finished,
                    southern=bool(user_context.get("southern")),
                    just_finished=saved["updated_at"],
                    zone=zone_named(user_context.get("time_zone")),
                )

        view = await game.render(
            state=updated_state,
            user_context=user_context,
        )
        view.personal_best = best
        view.new_sticker = new_sticker
        view.sticker_note = sticker_note
        view.ongoing = game.definition.ongoing
        return saved, view

    async def collection(
        self, *, session: AsyncSession, user_id: str, southern: bool, time_zone: str | None = None
    ) -> dict[str, Any]:
        """This player's sticker albums (games/core/collection.py), their days
        counted in ``time_zone`` (the browser's, e.g. "America/New_York")."""
        async with session.begin():
            finished = await self.repository.finished_games(session=session, user_id=user_id)
        return collection_view(finished, southern=southern, zone=zone_named(time_zone))

    @staticmethod
    def _ratio(score: tuple[int, int]) -> tuple[float, int]:
        right, total = score
        return (right / total if total else 0.0, right)

    async def _is_new_best(self, *, session: AsyncSession, game, user_id: str, record_id: str, state) -> bool:
        """Whether a game just finished beats every earlier one at the same
        level. Not on a first game (nothing to beat), nor on a tie."""
        score = game.score(state)
        if score is None:
            return False
        key = game.best_key(state)
        earlier = []
        for _, session_id, past in await self.repository.completed_states(
            session=session, user_id=user_id, game_id=game.definition.id
        ):
            if session_id == record_id:
                continue
            try:
                past_score = game.score(past)
            except (KeyError, TypeError, ValueError):
                continue
            if past_score is not None and game.best_key(past) == key:
                earlier.append(self._ratio(past_score))
        return bool(earlier) and self._ratio(score) > max(earlier)

    async def bests(self, *, session: AsyncSession, user_id: str) -> list[dict[str, Any]]:
        """The player's best score in each game, at each level or topic."""
        found: dict[tuple[str, str], tuple[int, int]] = {}
        async with session.begin():
            rows = await self.repository.completed_states(session=session, user_id=user_id)
        for game_id, _, state in rows:
            try:
                game = self.registry.get(game_id)
                score = game.score(state)
                key = game.best_key(state)
            except (KeyError, TypeError, ValueError):
                continue
            if score is None:
                continue
            current = found.get((game_id, key))
            if current is None or self._ratio(score) > self._ratio(current):
                found[(game_id, key)] = score
        return [
            {"game_id": game_id, "key": key, "right": right, "total": total}
            for (game_id, key), (right, total) in sorted(found.items())
        ]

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