import asyncio
from copy import deepcopy
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import SafetyEvent
from .models import SafetyAssessment


class SafetyEventRepository:
    """Stores safety events in PostgreSQL when available, otherwise in memory."""

    def __init__(self) -> None:
        self._events: list[dict[str, Any]] = []
        self._lock = asyncio.Lock()

    async def record(
        self,
        *,
        user_id: str,
        conversation_id: str | None,
        assessment: SafetyAssessment,
        session: AsyncSession | None = None,
        game_session_id: str | None = None,
    ) -> dict[str, Any]:
        if session is not None:
            try:
                event = SafetyEvent(
                    user_id=user_id,
                    conversation_id=conversation_id,
                    # A typed game answer: which game (the only link for Games-page games).
                    game_session_id=UUID(game_session_id) if game_session_id else None,
                    level=assessment.level.value,
                    category=assessment.category.value,
                    source=assessment.source,
                    rule_ids=[match.rule_id for match in assessment.rule_matches],
                    needs_human_review=assessment.needs_human_review,
                    created_at=datetime.now(UTC),
                )
                # A savepoint keeps a failed insert from poisoning the
                # caller's transaction (which also saves the chat turn).
                async with session.begin_nested():
                    session.add(event)
                    await session.flush()
                return {
                    "id": str(event.id),
                    "level": event.level,
                    "category": event.category,
                    "created_at": event.created_at,
                }
            except Exception:
                pass

        event = {
            "id": str(uuid4()),
            "user_id": user_id,
            "conversation_id": conversation_id,
            "game_session_id": game_session_id,
            "level": assessment.level.value,
            "category": assessment.category.value,
            "source": assessment.source,
            "rule_ids": [match.rule_id for match in assessment.rule_matches],
            "needs_human_review": assessment.needs_human_review,
            "created_at": datetime.now(UTC),
        }

        async with self._lock:
            self._events.append(event)

        return deepcopy(event)
