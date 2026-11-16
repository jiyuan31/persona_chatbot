from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import AppFeedback, AppFeedbackImage, Conversation, Message, MessageFeedback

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
    "answered_by",
    "prompt_version",
)
# The user's settings the reply was written with (services/chatbot.py
# reply_settings), copied as top-level keys.
SETTING_KEYS = ("response_length", "ask_before_advice", "follow_up_frequency")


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
    settings = metadata.get("reply_settings") or {}
    context.update({key: settings[key] for key in SETTING_KEYS if settings.get(key) is not None})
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


# Context keys about the user's mood. Removed when the rated reply is
# deleted: deleting a conversation also deletes the moods noted in it (the
# mood page, backend/mood/routes.py), so no copy outlives it here.
MOOD_CONTEXT_KEYS = ("affect",)


async def detach_feedback(
    *,
    session: AsyncSession,
    conversation_id: str | None = None,
    message_ids: Iterable[UUID] = (),
) -> None:
    """Keep ratings of replies that are being deleted, without their comments
    or the mood noted with them.

    Called before the messages are deleted: SQLite does not apply
    ON DELETE SET NULL unless foreign keys are switched on.
    """
    conditions = []
    if conversation_id is not None:
        conditions.append(MessageFeedback.conversation_id == conversation_id)
    ids = list(message_ids)
    if ids:
        conditions.append(MessageFeedback.message_id.in_(ids))
    for condition in conditions:
        rows = (await session.scalars(select(MessageFeedback).where(condition))).all()
        for row in rows:
            row.message_id = None
            row.conversation_id = None
            row.comment = None
            context = row.context or {}
            if any(key in context for key in MOOD_CONTEXT_KEYS):
                row.context = {key: value for key, value in context.items() if key not in MOOD_CONTEXT_KEYS}
    # Written now, so the rows are detached before the messages they point to go.
    await session.flush()


def app_feedback_dict(row: AppFeedback, image_ids: Iterable[UUID] = ()) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "kind": row.kind,
        "area": row.area,
        "message": row.message,
        "images": [{"id": str(image_id)} for image_id in image_ids],
        "created_at": row.created_at,
    }


class AppFeedbackRepository:
    """Problems and suggestions sent from the Send feedback page."""

    async def add(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        kind: str,
        area: str | None,
        message: str,
        user_agent: str | None,
        images: Iterable[tuple[str, bytes]] = (),
    ) -> tuple[AppFeedback, list[UUID]]:
        """Saves the report and its pictures, given as (content type, bytes)."""
        row = AppFeedback(
            user_id=user_id,
            kind=kind,
            area=area,
            message=message,
            user_agent=user_agent[:300] if user_agent else None,
            created_at=datetime.now(UTC),
        )
        session.add(row)
        await session.flush()
        pictures = [
            AppFeedbackImage(
                feedback_id=row.id,
                position=position,
                content_type=content_type,
                data=data,
                size=len(data),
            )
            for position, (content_type, data) in enumerate(images)
        ]
        session.add_all(pictures)
        await session.flush()
        return row, [picture.id for picture in pictures]

    async def count_since(self, *, session: AsyncSession, user_id: str, since: datetime) -> int:
        result = await session.execute(
            select(func.count())
            .select_from(AppFeedback)
            .where(AppFeedback.user_id == user_id, AppFeedback.created_at >= since)
        )
        return int(result.scalar_one())

    async def for_user(
        self, *, session: AsyncSession, user_id: str, limit: int = 20
    ) -> list[tuple[AppFeedback, list[UUID]]]:
        """The user's own reports, newest first, with their pictures' ids."""
        result = await session.execute(
            select(AppFeedback)
            .where(AppFeedback.user_id == user_id)
            .order_by(AppFeedback.created_at.desc())
            .limit(limit)
        )
        rows = list(result.scalars())
        pictures = await image_ids_for(session, [row.id for row in rows])
        return [(row, pictures.get(row.id, [])) for row in rows]

    async def get_image(
        self, *, session: AsyncSession, user_id: str, image_id: UUID
    ) -> AppFeedbackImage | None:
        """One picture from the user's own reports."""
        result = await session.execute(
            select(AppFeedbackImage)
            .join(AppFeedback, AppFeedback.id == AppFeedbackImage.feedback_id)
            .where(AppFeedbackImage.id == image_id, AppFeedback.user_id == user_id)
        )
        return result.scalar_one_or_none()


async def image_ids_for(session: AsyncSession, feedback_ids: list[UUID]) -> dict[UUID, list[UUID]]:
    """Picture ids by report, in the order they were added (without their bytes)."""
    if not feedback_ids:
        return {}
    result = await session.execute(
        select(AppFeedbackImage.feedback_id, AppFeedbackImage.id)
        .where(AppFeedbackImage.feedback_id.in_(feedback_ids))
        .order_by(AppFeedbackImage.position)
    )
    pictures: dict[UUID, list[UUID]] = {}
    for feedback_id, image_id in result:
        pictures.setdefault(feedback_id, []).append(image_id)
    return pictures
