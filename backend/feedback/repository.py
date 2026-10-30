from collections.abc import Iterable
from typing import Any
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import Conversation, Message, MessageFeedback

# Assistant-message metadata copied into ``context`` when a reply is rated.
# Message text is never copied: the rating must outlive the reply.
CONTEXT_KEYS = (
    "safety_level",
    "gmmar_stage",
    "question_policy",
    "interaction",
    "subject",
    "affect",
    "grounding",
    "not_covered",
    "personal_health_question",
    "support_nudge",
    "support_kind",
    "group_offer",
    "analysis_unavailable",
    "stream_replaced",
)


def feedback_context(message: Message, conversation: Conversation) -> dict[str, Any]:
    metadata = message.message_metadata or {}
    context: dict[str, Any] = {
        key: metadata[key] for key in CONTEXT_KEYS if metadata.get(key) is not None
    }
    # Kept as flags/counts: the lists themselves may quote the reply.
    if "repetition_adjustments" in metadata:
        context["repetition_adjusted"] = bool(metadata["repetition_adjustments"])
    if metadata.get("journal_adjustments"):
        context["journal_adjusted"] = True
    if metadata.get("citations"):
        context["citation_count"] = len(metadata["citations"])
    if metadata.get("activity"):
        context["activity_suggested"] = True
    context["session_type"] = conversation.session_type
    context["privacy_mode"] = conversation.privacy_mode
    context["focus"] = conversation.focus or "self"
    context["reply_length"] = len(message.content.split())
    return context


def feedback_dict(row: MessageFeedback) -> dict[str, Any]:
    return {
        "rating": row.rating,
        "reasons": list(row.reasons or []),
        "comment": row.comment,
        "updated_at": row.updated_at,
    }


class FeedbackRepository:
    async def get_ratable_message(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        message_id: UUID,
    ) -> tuple[Message, Conversation] | None:
        """The user's own assistant reply in a conversation they can still see."""
        from ..conversation.repository import ConversationRepository

        message = await session.get(Message, message_id)
        if message is None or message.user_id != user_id or message.role != "assistant":
            return None
        conversation = await ConversationRepository().get_owned(
            session=session,
            user_id=user_id,
            conversation_id=message.conversation_id,
        )
        if conversation is None:
            return None
        return message, conversation

    async def get(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        message_id: UUID,
    ) -> MessageFeedback | None:
        result = await session.execute(
            select(MessageFeedback).where(
                MessageFeedback.message_id == message_id,
                MessageFeedback.user_id == user_id,
            )
        )
        return result.scalar_one_or_none()

    async def save(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        message: Message,
        conversation: Conversation,
        rating: int,
        reasons: list[str],
        comment: str | None,
    ) -> MessageFeedback:
        row = await self.get(session=session, user_id=user_id, message_id=message.id)
        if row is None:
            row = MessageFeedback(
                user_id=user_id,
                message_id=message.id,
                conversation_id=conversation.id,
            )
            session.add(row)
        row.rating = rating
        row.reasons = reasons
        row.comment = comment
        # Re-copied on every change, so it describes the reply as rated last.
        row.context = feedback_context(message, conversation)
        await session.flush()
        await session.refresh(row)
        return row

    async def delete(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        message_id: UUID,
    ) -> bool:
        row = await self.get(session=session, user_id=user_id, message_id=message_id)
        if row is None:
            return False
        await session.delete(row)
        await session.flush()
        return True

    async def for_messages(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        message_ids: Iterable[str],
    ) -> dict[str, dict[str, Any]]:
        """Feedback by message id, for showing the buttons' state."""
        ids = []
        for message_id in message_ids:
            try:
                ids.append(UUID(message_id))
            except ValueError:
                continue
        if not ids:
            return {}
        result = await session.execute(
            select(MessageFeedback).where(
                MessageFeedback.user_id == user_id,
                MessageFeedback.message_id.in_(ids),
            )
        )
        return {str(row.message_id): feedback_dict(row) for row in result.scalars()}


async def detach_feedback(
    *,
    session: AsyncSession,
    conversation_id: str | None = None,
    message_ids: Iterable[UUID] = (),
) -> None:
    """Keep ratings of replies that are being deleted, without their comments.

    Called before the messages are deleted: SQLite does not apply
    ON DELETE SET NULL unless foreign keys are switched on.
    """
    values = {"message_id": None, "conversation_id": None, "comment": None}
    if conversation_id is not None:
        await session.execute(
            update(MessageFeedback)
            .where(MessageFeedback.conversation_id == conversation_id)
            .values(**values)
        )
    ids = list(message_ids)
    if ids:
        await session.execute(
            update(MessageFeedback)
            .where(MessageFeedback.message_id.in_(ids))
            .values(**values)
        )
