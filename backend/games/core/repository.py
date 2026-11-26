from copy import deepcopy
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...database.models import GameSessionRecord


class GameSessionRepository:
    async def create(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        conversation_id: str | None,
        game_id: str,
        game_version: int,
        state: dict[str, Any],
    ) -> dict[str, Any]:
        record = GameSessionRecord(
            id=uuid4(),
            user_id=user_id,
            conversation_id=conversation_id,
            game_id=game_id,
            game_version=game_version,
            status="active",
            state=deepcopy(state),
        )
        session.add(record)
        await session.flush()
        return self._to_dict(record)

    async def get(
        self,
        *,
        session: AsyncSession,
        session_id: str,
        user_id: str,
    ) -> dict[str, Any] | None:
        try:
            session_uuid = UUID(session_id)
        except ValueError:
            return None
        statement = select(GameSessionRecord).where(
            GameSessionRecord.id == session_uuid,
            GameSessionRecord.user_id == user_id,
        )
        result = await session.execute(statement)
        record = result.scalar_one_or_none()
        return self._to_dict(record) if record is not None else None

    async def update(
        self,
        *,
        session: AsyncSession,
        record: GameSessionRecord,
        state: dict[str, Any],
        status: str,
        game_version: int,
    ) -> dict[str, Any]:
        record.state = deepcopy(state)
        record.status = status
        record.game_version = game_version
        record.updated_at = datetime.now(UTC)
        await session.flush()
        return self._to_dict(record)

    async def recent_states(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        game_id: str,
        limit: int,
    ) -> list[dict[str, Any]]:
        """The saved states of this player's latest games of one kind, newest first."""
        statement = (
            select(GameSessionRecord.state)
            .where(
                GameSessionRecord.user_id == user_id,
                GameSessionRecord.game_id == game_id,
            )
            .order_by(GameSessionRecord.created_at.desc())
            .limit(limit)
        )
        result = await session.execute(statement)
        return [deepcopy(state) for state in result.scalars() if isinstance(state, dict)]

    async def completed_states(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        game_id: str | None = None,
    ) -> list[tuple[str, str, dict[str, Any]]]:
        """(game id, session id, state) of this player's games played to the
        end, for personal bests; one game's, or all of them."""
        statement = select(GameSessionRecord.game_id, GameSessionRecord.id, GameSessionRecord.state).where(
            GameSessionRecord.user_id == user_id,
            GameSessionRecord.status == "completed",
        )
        if game_id is not None:
            statement = statement.where(GameSessionRecord.game_id == game_id)
        result = await session.execute(statement)
        return [
            (row.game_id, str(row.id), deepcopy(row.state)) for row in result if isinstance(row.state, dict)
        ]

    async def finished_games(self, *, session: AsyncSession, user_id: str) -> list[tuple[str, Any]]:
        """(game id, when it was finished) for each game this player played to
        the end, for the sticker albums (games/core/collection.py)."""
        statement = select(GameSessionRecord.game_id, GameSessionRecord.updated_at).where(
            GameSessionRecord.user_id == user_id,
            GameSessionRecord.status == "completed",
        )
        result = await session.execute(statement)
        return [(row.game_id, row.updated_at) for row in result if row.updated_at is not None]

    async def get_record_for_update(
        self,
        *,
        session: AsyncSession,
        session_id: str,
        user_id: str,
    ) -> GameSessionRecord | None:
        try:
            session_uuid = UUID(session_id)
        except ValueError:
            return None
        statement = (
            select(GameSessionRecord)
            .where(
                GameSessionRecord.id == session_uuid,
                GameSessionRecord.user_id == user_id,
            )
            .with_for_update()
        )
        result = await session.execute(statement)
        return result.scalar_one_or_none()

    async def open_record_for_update(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        game_id: str,
    ) -> GameSessionRecord | None:
        """This player's unfinished save of one game, the latest: an ongoing
        game (My Garden) has one save, opened again each time."""
        statement = (
            select(GameSessionRecord)
            .where(
                GameSessionRecord.user_id == user_id,
                GameSessionRecord.game_id == game_id,
                GameSessionRecord.status.in_(("active", "paused")),
            )
            .order_by(GameSessionRecord.created_at.desc())
            .limit(1)
            .with_for_update()
        )
        result = await session.execute(statement)
        return result.scalar_one_or_none()

    @staticmethod
    def _to_dict(record: GameSessionRecord) -> dict[str, Any]:
        return {
            "id": str(record.id),
            "user_id": record.user_id,
            "conversation_id": record.conversation_id,
            "game_id": record.game_id,
            "game_version": record.game_version,
            "status": record.status,
            "state": deepcopy(record.state),
            "created_at": record.created_at,
            "updated_at": record.updated_at,
        }