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