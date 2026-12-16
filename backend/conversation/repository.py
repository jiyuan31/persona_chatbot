import re
from collections.abc import Awaitable, Callable
from copy import deepcopy
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID, uuid4

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import (
    ActivityInteraction,
    Conversation,
    ConversationStateRecord,
    ConversationSummary,
    GameSessionRecord,
    JournalEntry,
    Message,
    SafetyEvent,
    User,
    UserMemory,
)
from .mood_titles import is_mood_title
from .privacy import ConversationPrivacyMode, private_expiry
from ..feedback.repository import detach_feedback
from ..gmmar.session_modes import SessionType
from ..memory.models import MemoryStatus

VISIBLE_STATUSES = ("active", "completed")


class ConversationNotFoundError(LookupError):
    """Raised when a conversation is missing, deleted, or owned by someone else."""


def _as_utc(moment: datetime) -> datetime:
    """A time in UTC, as stored; a time without a zone is taken as UTC."""
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)


def _contains(text: str) -> str:
    """A LIKE pattern for ``text`` anywhere, lowercased, with %, _ and \\ literal."""
    escaped = re.sub(r"([\\%_])", r"\\\1", " ".join(text.split()).lower())
    return f"%{escaped}%"


def _not_expired(now: datetime):
    # Saved conversations never expire; private ones vanish at expires_at.
    return or_(
        Conversation.privacy_mode == ConversationPrivacyMode.SAVED.value,
        Conversation.expires_at.is_(None),
        Conversation.expires_at > now,
    )


def _message_dict(message: Message) -> dict[str, Any]:
    return {
        "id": str(message.id),
        "role": message.role,
        "content": message.content,
        "created_at": message.created_at,
        "metadata": deepcopy(message.message_metadata or {}),
    }


class ConversationRepository:
    async def ensure_user(
        self,
        *,
        session: AsyncSession,
        user_id: str,
    ) -> None:
        if await session.get(User, user_id) is None:
            session.add(User(id=user_id, is_active=True))
            await session.flush()

    async def ensure_conversation(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        conversation_id: str,
    ) -> Conversation:
        """Legacy implicit creation. No route uses this any more; tests do."""
        conversation = await session.get(Conversation, conversation_id)

        if conversation is not None:
            if conversation.user_id != user_id:
                raise PermissionError(
                    "Conversation does not belong to user."
                )
            return conversation
        now = datetime.now(UTC)
        conversation = Conversation(
            id=conversation_id,
            user_id=user_id,
            status="active",
            created_at=now,
            updated_at=now,
            last_message_at=now,
        )
        session.add(conversation)
        await session.flush()
        return conversation

    async def get_owned(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        conversation_id: str,
    ) -> Conversation | None:
        result = await session.execute(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.user_id == user_id,
                Conversation.status != "deleted",
                _not_expired(datetime.now(UTC)),
            )
        )
        return result.scalar_one_or_none()

    async def create(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        conversation_id: str | None = None,
        title: str | None = None,
        privacy_mode: ConversationPrivacyMode = ConversationPrivacyMode.SAVED,
        session_type: SessionType = SessionType.TALK,
        focus: str = "self",
        context_entry_id: str | None = None,
        context_photo_id: str | None = None,
    ) -> Conversation:
        await self.ensure_user(session=session, user_id=user_id)
        if conversation_id is not None:
            # Idempotent path for the legacy Chainlit client.
            existing = await session.get(Conversation, conversation_id)
            if existing is not None:
                if existing.user_id != user_id or existing.status == "deleted":
                    raise ConversationNotFoundError(conversation_id)
                return existing
        now = datetime.now(UTC)  # set in Python to avoid async lazy loads
        conversation = Conversation(
            id=conversation_id or str(uuid4()),
            user_id=user_id,
            title=" ".join(title.split())[:200] if title else None,
            status="active",
            created_at=now,
            updated_at=now,
            last_message_at=now,
            privacy_mode=privacy_mode.value,
            session_type=session_type.value,
            focus=focus,
            context_entry_id=context_entry_id,
            context_photo_id=context_photo_id,
            expires_at=(
                private_expiry(now)
                if privacy_mode == ConversationPrivacyMode.EPHEMERAL
                else None
            ),
        )
        session.add(conversation)
        await session.flush()
        return conversation

    async def update(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        conversation_id: str,
        title: str | None = None,
        status: Literal["active", "archived"] | None = None,
        clear_context: bool = False,
    ) -> Conversation | None:
        conversation = await self.get_owned(
            session=session,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        if conversation is None:
            return None
        if title is not None:
            conversation.title = " ".join(title.split())[:200]
        if status is not None:
            conversation.status = status
        if clear_context:
            conversation.context_entry_id = None
            conversation.context_photo_id = None
        # last_message_at is untouched, so list order does not jump.
        conversation.updated_at = datetime.now(UTC)
        await session.flush()
        return conversation

    async def delete_saved(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        conversation_id: str,
    ) -> bool:
        """Permanently delete one of the user's saved conversations.

        The interface says this cannot be undone, so nothing is kept to
        restore it. Memories the user confirmed are kept, as the delete
        dialog promises. Returns False if it is not one of the user's.
        """
        conversation = await self.get_owned(
            session=session,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        if conversation is None:
            return False
        await self.purge(
            session=session,
            conversation_id=conversation_id,
            keep_confirmed_memories=True,
        )
        return True

    async def purge(
        self,
        *,
        session: AsyncSession,
        conversation_id: str,
        keep_confirmed_memories: bool = False,
    ) -> None:
        """Permanently delete a conversation and everything stored with it.

        Child rows are deleted explicitly because SQLite does not enforce
        ON DELETE rules unless foreign keys are switched on. Safety events
        hold no message text and are kept, detached from the conversation.

        ``keep_confirmed_memories`` (a saved conversation the user deleted):
        memories they already answered are kept, detached from the deleted
        messages; offers they never answered are removed with the messages.
        """
        # Ratings are kept for evaluation, without their comments.
        await detach_feedback(session=session, conversation_id=conversation_id)
        for model, column in (
            (Message, Message.conversation_id),
            (ConversationSummary, ConversationSummary.conversation_id),
            (ConversationStateRecord, ConversationStateRecord.conversation_id),
            (GameSessionRecord, GameSessionRecord.conversation_id),
            (ActivityInteraction, ActivityInteraction.conversation_id),
        ):
            await session.execute(delete(model).where(column == conversation_id))
        if keep_confirmed_memories:
            await session.execute(
                delete(UserMemory).where(
                    UserMemory.source_conversation_id == conversation_id,
                    UserMemory.status == MemoryStatus.PENDING.value,
                )
            )
            await session.execute(
                update(UserMemory)
                .where(UserMemory.source_conversation_id == conversation_id)
                .values(source_conversation_id=None, source_message_id=None)
            )
        else:
            # Private sessions never create memories; this is a safety net.
            await session.execute(
                delete(UserMemory).where(
                    UserMemory.source_conversation_id == conversation_id
                )
            )
        # Journal entries the user chose to keep outlive the conversation.
        await session.execute(
            update(JournalEntry)
            .where(JournalEntry.conversation_id == conversation_id)
            .values(conversation_id=None)
        )
        await session.execute(
            update(SafetyEvent)
            .where(SafetyEvent.conversation_id == conversation_id)
            .values(conversation_id=None)
        )
        await session.execute(
            delete(Conversation).where(Conversation.id == conversation_id)
        )

    async def purge_private(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        conversation_id: str,
    ) -> bool:
        """End a private session now. Returns False if it is not one of the user's."""
        conversation = await session.get(Conversation, conversation_id)
        if (
            conversation is None
            or conversation.user_id != user_id
            or conversation.privacy_mode != ConversationPrivacyMode.EPHEMERAL.value
        ):
            return False
        await self.purge(session=session, conversation_id=conversation_id)
        return True

    async def keep_private(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        conversation_id: str,
    ) -> Conversation | None:
        """"Keep this conversation": a private session becomes a saved one,
        in the history and no longer deleted. Only what is said from now on
        is noted for mood, memories and summaries; nothing is worked out for
        the private part afterwards. None if it is not one of the user's."""
        conversation = await self.get_owned(
            session=session, user_id=user_id, conversation_id=conversation_id
        )
        if conversation is None:
            return None
        if conversation.privacy_mode == ConversationPrivacyMode.EPHEMERAL.value:
            conversation.privacy_mode = ConversationPrivacyMode.SAVED.value
            conversation.expires_at = None
            # Set here, as update() does: left to the database it would have
            # to be read back afterwards. last_message_at is untouched.
            conversation.updated_at = datetime.now(UTC)
            await session.flush()
        return conversation

    async def purge_expired_private(
        self,
        *,
        session: AsyncSession,
        now: datetime | None = None,
    ) -> list[tuple[str, str]]:
        """Delete every private session past its expiry; returns (user_id, id) pairs."""
        now = now or datetime.now(UTC)
        result = await session.execute(
            select(Conversation.user_id, Conversation.id).where(
                Conversation.privacy_mode == ConversationPrivacyMode.EPHEMERAL.value,
                Conversation.expires_at <= now,
            )
        )
        expired = [(user_id, conversation_id) for user_id, conversation_id in result]
        for _, conversation_id in expired:
            await self.purge(session=session, conversation_id=conversation_id)
        return expired

    async def recent_assistant_metadata(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        since: datetime,
        limit: int = 30,
    ) -> list[tuple[dict[str, Any], datetime]]:
        """Metadata of the user's recent replies in saved conversations, newest first.

        Used to notice caregiver strain over several conversations; private
        sessions are never included.
        """
        result = await session.execute(
            select(Message.message_metadata, Message.created_at)
            .join(Conversation, Conversation.id == Message.conversation_id)
            .where(
                Message.user_id == user_id,
                Message.role == "assistant",
                Message.created_at >= since,
                Conversation.privacy_mode == ConversationPrivacyMode.SAVED.value,
                Conversation.status != "deleted",
            )
            .order_by(Message.created_at.desc())
            .limit(limit)
        )
        return [(metadata or {}, created_at) for metadata, created_at in result.all()]

    async def last_support_nudge_at(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        since: datetime,
    ) -> datetime | None:
        """When a reply in a saved conversation last raised support, if since ``since``.

        Looked up directly: the cooldown must hold however many replies came
        after it (``recent_assistant_metadata`` only returns the latest few).
        """
        return await session.scalar(
            select(Message.created_at)
            .join(Conversation, Conversation.id == Message.conversation_id)
            .where(
                Message.user_id == user_id,
                Message.role == "assistant",
                Message.created_at >= since,
                Message.message_metadata["support_nudge"].as_string().is_not(None),
                Conversation.privacy_mode == ConversationPrivacyMode.SAVED.value,
                Conversation.status != "deleted",
            )
            .order_by(Message.created_at.desc())
            .limit(1)
        )

    async def last_check_in_at(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        since: datetime,
    ) -> datetime | None:
        """When a reply in a saved conversation last checked on a caregiver
        (a check-in, or support raised in its place), if since ``since``.

        Across all saved conversations, so opening a new conversation does
        not mean being asked again (gmmar/caregiving.py, CHECK_IN_COOLDOWN).
        """
        metadata = Message.message_metadata
        return await session.scalar(
            select(Message.created_at)
            .join(Conversation, Conversation.id == Message.conversation_id)
            .where(
                Message.user_id == user_id,
                Message.role == "assistant",
                Message.created_at >= since,
                or_(
                    metadata["caregiver_check_in"].as_string().is_not(None),
                    metadata["support_form"].as_string().is_not(None),
                ),
                Conversation.privacy_mode == ConversationPrivacyMode.SAVED.value,
                Conversation.status != "deleted",
            )
            .order_by(Message.created_at.desc())
            .limit(1)
        )

    async def last_group_offer_at(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        since: datetime,
    ) -> datetime | None:
        """When a reply in a saved conversation last offered "Find a group"
        because the user felt lonely, if since ``since``. (Private sessions
        never make that offer: it needs mood tracking.)"""
        return await session.scalar(
            select(Message.created_at)
            .join(Conversation, Conversation.id == Message.conversation_id)
            .where(
                Message.user_id == user_id,
                Message.role == "assistant",
                Message.created_at >= since,
                Message.message_metadata["group_offer"].as_string() == "lonely",
                Conversation.privacy_mode == ConversationPrivacyMode.SAVED.value,
                Conversation.status != "deleted",
            )
            .order_by(Message.created_at.desc())
            .limit(1)
        )

    async def list_for_user(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Literal["active", "archived"] = "active",
        search: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> list[dict[str, Any]]:
        """``search`` keeps the conversations whose title, or one of the
        user's own messages, contains it (ignoring case). Replies are not
        searched: the user looks for what they talked about, and the
        assistant's wording would match almost any common word.

        ``since`` / ``until`` keep the conversations last talked in within
        that period, the date the list shows for each one (a search such as
        "3 November"). A time without a zone is taken as UTC."""
        message_count = (
            select(func.count(Message.id))
            .where(
                Message.conversation_id == Conversation.id,
                Message.user_id == user_id,
            )
            .correlate(Conversation)
            .scalar_subquery()
        )
        status_filter = (
            Conversation.status == "archived"
            if status == "archived"
            else Conversation.status.in_(VISIBLE_STATUSES)
        )
        statement = (
            select(Conversation, message_count)
            # Private sessions never appear in history.
            .where(
                Conversation.user_id == user_id,
                Conversation.privacy_mode == ConversationPrivacyMode.SAVED.value,
                status_filter,
            )
            .order_by(
                Conversation.last_message_at.desc(),
                Conversation.id.desc(),
            )
            .offset(offset)
            .limit(limit)
        )
        if since is not None:
            statement = statement.where(Conversation.last_message_at >= _as_utc(since))
        if until is not None:
            statement = statement.where(Conversation.last_message_at < _as_utc(until))
        if search and search.strip():
            pattern = _contains(search)
            said_it = (
                select(Message.id)
                .where(
                    Message.conversation_id == Conversation.id,
                    Message.user_id == user_id,
                    Message.role == "user",
                    func.lower(Message.content).like(pattern, escape="\\"),
                )
                .correlate(Conversation)
                .exists()
            )
            statement = statement.where(
                or_(
                    func.lower(Conversation.title).like(pattern, escape="\\"),
                    said_it,
                )
            )
        result = await session.execute(statement)
        return [
            {
                "id": conversation.id,
                "title": conversation.title,
                # Message text is never sent for the list: see ConversationSummary.
                "preview": None,
                "updated_at": conversation.updated_at,
                "message_count": int(count),
                "status": conversation.status,
                "created_at": conversation.created_at,
                "last_message_at": conversation.last_message_at,
                "privacy_mode": conversation.privacy_mode,
                "expires_at": conversation.expires_at,
                "session_type": conversation.session_type,
                "focus": conversation.focus or "self",
            }
            for conversation, count in result
        ]

    async def get_transcript(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        conversation_id: str,
        limit: int = 80,
    ) -> list[dict[str, Any]]:
        statement = (
            select(Message)
            .where(
                Message.conversation_id == conversation_id,
                Message.user_id == user_id,
            )
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(limit)
        )
        result = await session.execute(statement)
        messages = list(result.scalars())
        messages.reverse()
        return [_message_dict(message) for message in messages]

    async def get_messages_before(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        conversation_id: str,
        before_id: str,
        limit: int = 51,
    ) -> list[dict[str, Any]]:
        """Return up to `limit` messages older than the anchor, oldest first."""
        try:
            anchor_id = UUID(before_id)
        except ValueError:
            return []
        anchor = (
            await session.execute(
                select(Message).where(
                    Message.id == anchor_id,
                    Message.conversation_id == conversation_id,
                    Message.user_id == user_id,
                )
            )
        ).scalar_one_or_none()
        if anchor is None:
            return []
        statement = (
            select(Message)
            .where(
                Message.conversation_id == conversation_id,
                Message.user_id == user_id,
                or_(
                    Message.created_at < anchor.created_at,
                    and_(
                        Message.created_at == anchor.created_at,
                        Message.id < anchor.id,
                    ),
                ),
            )
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(limit)
        )
        result = await session.execute(statement)
        messages = list(result.scalars())
        messages.reverse()
        return [_message_dict(message) for message in messages]

    async def count_messages(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        conversation_id: str,
    ) -> int:
        result = await session.execute(
            select(func.count(Message.id)).where(
                Message.conversation_id == conversation_id,
                Message.user_id == user_id,
            )
        )
        return int(result.scalar_one())

    async def get_after(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        conversation_id: str,
        offset: int,
        limit: int = 40,
    ) -> list[dict[str, Any]]:
        statement = (
            select(Message)
            .where(
                Message.conversation_id == conversation_id,
                Message.user_id == user_id,
            )
            .order_by(Message.created_at, Message.id)
            .offset(offset)
            .limit(limit)
        )
        result = await session.execute(statement)
        return [
            {
                "id": str(message.id),
                "role": message.role,
                "content": message.content,
            }
            for message in result.scalars()
        ]

    async def set_title_if_untitled(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        conversation_id: str,
        title: str,
    ) -> str | None:
        """Give an untitled conversation its generated topic; return the title.

        A title the user typed is never replaced, including one set while
        this turn was being answered. A stand-in title from a mood button
        (mood_titles.py) is replaced by the first topic.
        """
        conversation = await self.get_owned(
            session=session,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        if conversation is None:
            return None
        await session.refresh(conversation, attribute_names=["title"])
        if conversation.title and not is_mood_title(conversation.title):
            return conversation.title
        conversation.title = " ".join(title.split())[:200]
        # updated_at and last_message_at are untouched, like a rename.
        await session.flush()
        return conversation.title

    async def append(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        conversation_id: str,
        role: str,
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        conversation = await self.get_owned(
            session=session,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        if conversation is None:
            raise ConversationNotFoundError(conversation_id)

        message = Message(
            conversation_id=conversation_id,
            user_id=user_id,
            role=role,
            content=content,
            message_metadata=deepcopy(metadata or {}),
            created_at=datetime.now(UTC),
        )

        conversation.updated_at = message.created_at
        conversation.last_message_at = message.created_at
        if conversation.privacy_mode == ConversationPrivacyMode.EPHEMERAL.value:
            # The retention clock restarts on every message.
            conversation.expires_at = private_expiry(message.created_at)
        session.add(message)
        await session.flush()

        return {
            "id": str(message.id),
            "conversation_id": conversation_id,
            "user_id": user_id,
            "role": role,
            "content": content,
            "metadata": deepcopy(message.message_metadata),
            "created_at": message.created_at,
        }

    async def remove_last_turn(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        conversation_id: str,
        message_id: str,
        before_delete: Callable[[list[str]], Awaitable[None]] | None = None,
    ) -> list[dict[str, str]] | None:
        """Delete the user's latest message and everything after it (its reply).

        Used when the user edits their last message. Returns the deleted
        messages (id, role, content), oldest first, or None when
        ``message_id`` is not the latest user message.

        ``before_delete`` gets the ids of the messages about to go, while
        rows that point at them can still be found by those ids: deleting a
        message clears ``user_memories.source_message_id`` (ON DELETE SET
        NULL on PostgreSQL), so an offer looked up by message afterwards is
        never found.
        """
        latest = await session.execute(
            select(Message)
            .where(
                Message.conversation_id == conversation_id,
                Message.user_id == user_id,
                Message.role == "user",
            )
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(1)
        )
        anchor = latest.scalar_one_or_none()
        if anchor is None or str(anchor.id) != message_id:
            return None
        result = await session.execute(
            select(Message).where(
                Message.conversation_id == conversation_id,
                Message.user_id == user_id,
                or_(Message.id == anchor.id, Message.created_at > anchor.created_at),
            )
        )
        removed = sorted(result.scalars(), key=lambda message: (message.created_at, str(message.id)))
        deleted = [
            {"id": str(message.id), "role": message.role, "content": message.content}
            for message in removed
        ]
        if before_delete is not None:
            await before_delete([item["id"] for item in deleted])
        await detach_feedback(session=session, message_ids=[message.id for message in removed])
        for message in removed:
            await session.delete(message)
        await session.flush()
        return deleted

    async def message_exists(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        message_id: str,
    ) -> bool:
        result = await session.execute(
            select(Message.id).where(
                Message.id == UUID(message_id),
                Message.user_id == user_id,
            )
        )
        return result.scalar_one_or_none() is not None

    async def get_recent(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        conversation_id: str,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        statement = (
            select(Message)
            .where(
                Message.conversation_id == conversation_id,
                Message.user_id == user_id,
            )
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(limit)
        )

        result = await session.execute(statement)
        messages = list(result.scalars())
        messages.reverse()

        return [
            {
                "role": message.role,
                "content": message.content,
                "metadata": deepcopy(message.message_metadata),
                "created_at": message.created_at.isoformat(),
            }
            for message in messages
        ]
