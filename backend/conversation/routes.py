from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from sqlalchemy import select

from ..database.models import JournalEntry, UserPhoto
from ..database.session import get_db_session
from ..dependencies import get_current_user_id
from ..feedback.repository import FeedbackRepository
from ..gmmar.state_repository import conversation_state_repository
from ..schemas import (
    ContextEntry,
    ConversationCreatedResponse,
    ConversationCreateRequest,
    ConversationDetailResponse,
    ConversationHistoryResponse,
    ConversationMessagesPage,
    ConversationSummary,
    ConversationUpdateRequest,
    GreetingPreview,
)
from .greeting import greeting_asks_mood, render_greeting, topic_label
from .privacy import ConversationPrivacyMode
from ..gmmar.session_modes import SessionType
from .repository import ConversationNotFoundError, ConversationRepository

router = APIRouter(prefix="/conversations", tags=["conversations"])
repository = ConversationRepository()
feedback_repository = FeedbackRepository()

NOT_FOUND = {
    "code": "CONVERSATION_NOT_FOUND",
    "message": "Conversation was not found.",
}


async def owned_entry(session: AsyncSession, user_id: str, entry_id: str | None) -> JournalEntry | None:
    """One of the user's saved Journal entries, or None."""
    if entry_id is None:
        return None
    entry = await session.get(JournalEntry, entry_id)
    return entry if entry is not None and entry.user_id == user_id else None


def _context(entry: JournalEntry | None) -> ContextEntry | None:
    return ContextEntry(id=entry.id, title=entry.title) if entry is not None else None


async def owned_photo(session: AsyncSession, user_id: str, photo_id: str | None):
    """One of the user's album photos: id, title, taken and story (never the
    picture, which is not loaded), or None."""
    if photo_id is None:
        return None
    try:
        key = UUID(photo_id)
    except ValueError:
        return None
    result = await session.execute(
        select(UserPhoto.id, UserPhoto.title, UserPhoto.taken, UserPhoto.story).where(
            UserPhoto.id == key, UserPhoto.user_id == user_id
        )
    )
    return result.first()


def _photo_context(photo) -> ContextEntry | None:
    return ContextEntry(id=str(photo.id), title=photo.title) if photo is not None else None


async def _with_feedback(session: AsyncSession, user_id: str, messages: list[dict]) -> None:
    """Add the user's rating to each assistant reply, so the buttons show it."""
    ratings = await feedback_repository.for_messages(
        session=session,
        user_id=user_id,
        message_ids=[m["id"] for m in messages if m["role"] == "assistant"],
    )
    for message in messages:
        message["feedback"] = ratings.get(message["id"])


def _summary(conversation, *, message_count=0, context_entry=None, context_photo=None) -> ConversationSummary:
    return ConversationSummary(
        id=conversation.id,
        title=conversation.title,
        preview=None,
        message_count=message_count,
        status=conversation.status,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        last_message_at=conversation.last_message_at,
        privacy_mode=conversation.privacy_mode,
        expires_at=conversation.expires_at,
        session_type=conversation.session_type,
        focus=conversation.focus or "self",
        context_entry=context_entry,
        context_photo=context_photo,
    )


@router.get("", response_model=ConversationHistoryResponse)
async def list_conversations(
    offset: int = Query(0, ge=0, le=100_000),
    limit: int = Query(10, ge=1, le=50),  # default 10 keeps Chainlit's page math
    status: Literal["active", "archived"] = Query("active"),
    # "Find a conversation": words from the title or the user's own messages.
    q: str | None = Query(None, max_length=100),
    # ...or a date ("yesterday", "3 November"): the period the app worked out,
    # in the user's own time zone (frontend-next/lib/dateSearch.ts).
    since: datetime | None = Query(None),
    until: datetime | None = Query(None),
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> ConversationHistoryResponse:
    async with session.begin():
        rows = await repository.list_for_user(
            session=session,
            user_id=user_id,
            limit=limit + 1,
            offset=offset,
            status=status,
            search=q,
            since=since,
            until=until,
        )
    return ConversationHistoryResponse(
        conversations=rows[:limit],
        next_offset=offset + limit if len(rows) > limit else None,
    )


async def _greeting_text(
    request: Request,
    *,
    user_id: str,
    session_type: SessionType,
    local_hour: int | None,
    variant: int,
    focus: str = "self",
    ask_mood: bool = False,
    photo_title: str | None = None,
    topic: str | None = None,
) -> tuple[str, bool]:
    """The greeting, and whether it asks how the user is (mood buttons follow)."""
    context = await request.app.state.greeting_context(user_id)
    text = render_greeting(
        session_type=session_type,
        local_hour=local_hour,
        variant=variant,
        focus=focus,
        ask_mood=ask_mood,
        photo_title=photo_title,
        topic=topic,
        **context,
    )
    if photo_title or (topic_label(topic) and session_type == SessionType.TALK and focus != "care"):
        # It asks about the photo, or the topic, instead.
        return text, False
    asks = greeting_asks_mood(
        session_type=session_type,
        follow_up_frequency=context["follow_up_frequency"],
        focus=focus,
        ask_mood=ask_mood,
        mood_tracking=context.get("mood_tracking", True),
        check_in_frequency=context.get("check_in_frequency", "daily"),
    )
    return text, asks


# Registered before "/{conversation_id}" so "greeting" is not read as an id.
@router.get("/greeting", response_model=GreetingPreview)
async def preview_greeting(
    request: Request,
    session_type: Literal["talk", "journal", "information", "plan"] = Query("talk"),
    local_hour: int | None = Query(None, ge=0, le=23),
    variant: int = Query(0, ge=0, le=1000),
    focus: Literal["self", "care"] = Query("self"),
    ask_mood: bool = Query(False),
    # "Talk about this photo": the greeting asks about it.
    photo_id: str | None = Query(None, max_length=36),
    # "Or talk freely about…": the greeting asks about the topic.
    topic: Literal[
        "family_friends",
        "looking_back",
        "hobbies",
        "feeling_lonely",
        "missing_someone",
        "worries",
        "aches_pains",
    ] | None = Query(None),
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> GreetingPreview:
    """The greeting shown on the empty new-conversation screen.

    Nothing is stored; POST /conversations with the same ``greeting``
    options saves the same text as the first message.
    """
    photo = None
    if photo_id is not None:
        async with session.begin():
            photo = await owned_photo(session, user_id, photo_id)
    message, asks_mood = await _greeting_text(
        request,
        user_id=user_id,
        session_type=SessionType(session_type),
        local_hour=local_hour,
        variant=variant,
        focus=focus,
        ask_mood=ask_mood,
        photo_title=photo.title if photo is not None else None,
        topic=topic,
    )
    return GreetingPreview(message=message, asks_mood=asks_mood)


@router.post("", response_model=ConversationCreatedResponse, status_code=201)
async def create_conversation(
    payload: ConversationCreateRequest,
    request: Request,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> ConversationCreatedResponse:
    greeting_text = None
    greeting_asks = False
    photo = None
    if payload.context_photo_id is not None:
        async with session.begin():
            photo = await owned_photo(session, user_id, payload.context_photo_id)
        if photo is None:
            raise HTTPException(
                status_code=404,
                detail={"code": "PHOTO_NOT_FOUND", "message": "That photo was not found."},
            )
    if payload.greeting is not None:
        greeting_text, greeting_asks = await _greeting_text(
            request,
            user_id=user_id,
            session_type=SessionType(payload.session_type),
            local_hour=payload.greeting.local_hour,
            variant=payload.greeting.variant,
            focus=payload.focus,
            # Never in a private session: its mood is not kept.
            ask_mood=payload.greeting.ask_mood and payload.privacy_mode == "saved",
            photo_title=photo.title if photo is not None else None,
            topic=payload.greeting.topic,
        )
    # A topic chat is named after its topic, unless the app gave a title.
    topic_title = (
        topic_label(payload.greeting.topic)
        if payload.greeting is not None and payload.session_type == "talk" and payload.focus != "care"
        else None
    )
    greeting_message = None
    async with session.begin():
        entry = await owned_entry(session, user_id, payload.context_entry_id)
        if payload.context_entry_id is not None and (entry is None or not entry.summary):
            raise HTTPException(
                status_code=404,
                detail={"code": "JOURNAL_ENTRY_NOT_FOUND", "message": "That saved summary was not found."},
            )
        try:
            conversation = await repository.create(
                session=session,
                user_id=user_id,
                conversation_id=str(payload.id) if payload.id else None,
                title=payload.title or topic_title,
                privacy_mode=ConversationPrivacyMode(payload.privacy_mode),
                session_type=SessionType(payload.session_type),
                focus=payload.focus,
                context_entry_id=entry.id if entry is not None else None,
                context_photo_id=str(photo.id) if photo is not None else None,
            )
        except ConversationNotFoundError:
            raise HTTPException(status_code=404, detail=NOT_FOUND)
        # Creating with a known id is idempotent: only greet an empty one.
        if greeting_text is not None and not await repository.count_messages(
            session=session,
            user_id=user_id,
            conversation_id=conversation.id,
        ):
            # The assistant speaks first. Marked so the reply controls and
            # the journal summary offer are not shown under it.
            greeting_message = await repository.append(
                session=session,
                user_id=user_id,
                conversation_id=conversation.id,
                role="assistant",
                content=greeting_text,
                metadata={
                    "greeting": True,
                    "gmmar_stage": "greeting",
                    "safety_level": "none",
                    # It asked how the user is; mood buttons follow it.
                    **({"asks_mood": True} if greeting_asks else {}),
                    # Started on a topic: no daily check-in card under it
                    # (frontend-next/lib/moodGreeting.ts).
                    **({"topic": payload.greeting.topic} if topic_title else {}),
                },
            )
        summary = _summary(
            conversation,
            message_count=1 if greeting_message else 0,
            context_entry=_context(entry),
            context_photo=_photo_context(photo),
        )
    return ConversationCreatedResponse(
        **summary.model_dump(),
        greeting_message=greeting_message,
    )


@router.get("/{conversation_id}", response_model=ConversationDetailResponse)
async def get_conversation(
    conversation_id: str,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> ConversationDetailResponse:
    async with session.begin():
        conversation = await repository.get_owned(
            session=session,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        if conversation is None:
            raise HTTPException(status_code=404, detail=NOT_FOUND)
        count = await repository.count_messages(
            session=session,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        messages = await repository.get_transcript(
            session=session,
            user_id=user_id,
            conversation_id=conversation_id,
            limit=50,
        )
        await _with_feedback(session, user_id, messages)
        summary = _summary(
            conversation,
            message_count=count,
            context_entry=_context(
                await owned_entry(session, user_id, conversation.context_entry_id)
            ),
            context_photo=_photo_context(
                await owned_photo(session, user_id, conversation.context_photo_id)
            ),
        )
    return ConversationDetailResponse(
        **summary.model_dump(),
        messages=messages,
        has_older_messages=count > len(messages),
    )


@router.get("/{conversation_id}/messages", response_model=ConversationMessagesPage)
async def list_older_messages(
    conversation_id: str,
    before: UUID,
    limit: int = Query(50, ge=1, le=100),
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> ConversationMessagesPage:
    async with session.begin():
        conversation = await repository.get_owned(
            session=session,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        if conversation is None:
            raise HTTPException(status_code=404, detail=NOT_FOUND)
        rows = await repository.get_messages_before(
            session=session,
            user_id=user_id,
            conversation_id=conversation_id,
            before_id=str(before),
            limit=limit + 1,
        )
        await _with_feedback(session, user_id, rows)
    return ConversationMessagesPage(
        messages=rows[-limit:],
        has_older_messages=len(rows) > limit,
    )


@router.patch("/{conversation_id}", response_model=ConversationSummary)
async def update_conversation(
    conversation_id: str,
    payload: ConversationUpdateRequest,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> ConversationSummary:
    async with session.begin():
        if payload.status is not None:
            existing = await repository.get_owned(
                session=session,
                user_id=user_id,
                conversation_id=conversation_id,
            )
            if (
                existing is not None
                and existing.privacy_mode == ConversationPrivacyMode.EPHEMERAL.value
            ):
                # Archiving would keep it around; private sessions only end.
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "PRIVATE_SESSION",
                        "message": "Private sessions cannot be archived or restored.",
                    },
                )
        conversation = await repository.update(
            session=session,
            user_id=user_id,
            conversation_id=conversation_id,
            title=payload.title,
            status=payload.status,
            clear_context=payload.clear_context,
        )
        if conversation is None:
            raise HTTPException(status_code=404, detail=NOT_FOUND)
        count = await repository.count_messages(
            session=session,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        summary = _summary(
            conversation,
            message_count=count,
            context_entry=_context(
                await owned_entry(session, user_id, conversation.context_entry_id)
            ),
            context_photo=_photo_context(
                await owned_photo(session, user_id, conversation.context_photo_id)
            ),
        )
    return summary


@router.post("/{conversation_id}/keep", response_model=ConversationSummary)
async def keep_conversation(
    conversation_id: str,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> ConversationSummary:
    """"Keep this conversation" in a private session: from now on it is a
    saved conversation. Keeping one that is already saved changes nothing."""
    async with session.begin():
        conversation = await repository.keep_private(
            session=session, user_id=user_id, conversation_id=conversation_id
        )
        if conversation is None:
            raise HTTPException(status_code=404, detail=NOT_FOUND)
        count = await repository.count_messages(
            session=session, user_id=user_id, conversation_id=conversation_id
        )
        return _summary(
            conversation,
            message_count=count,
            context_entry=_context(await owned_entry(session, user_id, conversation.context_entry_id)),
            context_photo=_photo_context(await owned_photo(session, user_id, conversation.context_photo_id)),
        )


@router.delete("/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: str,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    async with session.begin():
        # Both are deleted permanently. A saved conversation keeps the
        # memories the user confirmed; a private session never has any.
        deleted = await repository.purge_private(
            session=session,
            user_id=user_id,
            conversation_id=conversation_id,
        ) or await repository.delete_saved(
            session=session,
            user_id=user_id,
            conversation_id=conversation_id,
        )
    await conversation_state_repository.forget(
        user_id=user_id, conversation_id=conversation_id
    )
    if not deleted:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return Response(status_code=204)
