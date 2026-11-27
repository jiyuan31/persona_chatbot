import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import SafetyEvent
from .models import SafetyAssessment

logger = logging.getLogger(__name__)


class SafetyEventRepository:
    """Records safety events (level, category, rules; never the message text)."""

    async def record(
        self,
        *,
        user_id: str,
        conversation_id: str | None,
        assessment: SafetyAssessment,
        session: AsyncSession,
        game_session_id: str | None = None,
    ) -> dict[str, Any] | None:
        """The stored event, or None when it could not be stored.

        A failed write does not stop the reply: someone in distress still
        gets their answer. It is logged instead. It used to be swallowed and
        kept in process memory, which nothing read and a restart emptied, so
        a missing audit row went unnoticed.
        """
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
        except Exception:
            logger.exception(
                "Recording a safety event failed: level=%s category=%s needs_human_review=%s",
                assessment.level.value,
                assessment.category.value,
                assessment.needs_human_review,
            )
            return None
        return {
            "id": str(event.id),
            "level": event.level,
            "category": event.category,
            "created_at": event.created_at,
        }
