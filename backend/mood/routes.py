"""The user's own mood history: what they chose and what the assistant guessed.

Each reply in a saved conversation may record the user's mood that turn:
``self_reported_mood`` when they tapped a mood button (or corrected a
guess here), otherwise ``affect``, the turn analysis's guess. This page
shows both, beside the user's own words, so they can see what was noted
and correct or forget it (CareMirror, Shi et al. 2026, §7.3.2 and §7.3.4:
inspect and correct what the AI concluded; control over the record).

A correction keeps the strain and low-mood flags in step, since those are
what decide support offers (gmmar/caregiving.py). Private sessions are
never included: nothing about them is kept.
"""

from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..conversation.privacy import ConversationPrivacyMode
from ..database.models import Conversation, Message
from ..database.session import get_db_session
from ..dependencies import get_current_user_id
from ..gmmar.caregiving import CHECK_IN_MOOD_AFFECTS, is_strained_check_in_mood

router = APIRouter(tags=["mood"])

MOOD_KEYS = (
    "affect",
    "inferred_affect",
    "self_reported_mood",
    "self_reported_mood_source",
    "low_mood",
    "caregiver_strain",
)
# Long enough to recognise what the turn was about, short enough to scan.
EXCERPT_LENGTH = 240
MAXIMUM_ENTRIES = 300
NOT_FOUND = {"code": "MOOD_NOT_FOUND", "message": "That mood was not found."}

ChosenMood = Literal["okay", "tired", "struggling"]


class MoodEntry(BaseModel):
    # The reply that recorded the mood; corrections and forgetting use it.
    id: str
    conversation_id: str
    conversation_title: str | None
    created_at: datetime
    # The mood the user chose (a button or a correction here), if any...
    chosen: ChosenMood | None
    # ..."check_in", "greeting" or "correction".
    chosen_source: str | None
    # ...and the assistant's guess (an Affect value), if one was made.
    guessed: str | None
    # What the user wrote that turn, shortened.
    user_words: str | None


class MoodHistory(BaseModel):
    entries: list[MoodEntry]


class MoodCorrection(BaseModel):
    mood: ChosenMood


def _excerpt(text: str | None) -> str | None:
    text = " ".join((text or "").split())
    if not text:
        return None
    if len(text) <= EXCERPT_LENGTH:
        return text
    return text[:EXCERPT_LENGTH].rsplit(" ", 1)[0] + "…"


def _has_mood(metadata: dict) -> bool:
    return bool(metadata.get("self_reported_mood") or metadata.get("affect"))


def _guess(metadata: dict) -> str | None:
    """The assistant's guess: kept as ``inferred_affect`` once the user
    chose a mood, otherwise ``affect`` itself."""
    if metadata.get("self_reported_mood"):
        return metadata.get("inferred_affect")
    return metadata.get("affect")


def corrected_metadata(metadata: dict, mood: str) -> dict:
    """The reply's metadata after the user says their mood was ``mood``.

    The guess is kept as ``inferred_affect`` (to measure agreement); the
    mood and the flags that decide support offers follow the correction: a
    strained mood is low mood, and on a turn about the person cared for
    also caregiver strain; "okay" clears both.
    """
    updated = dict(metadata)
    if "inferred_affect" not in updated and not updated.get("self_reported_mood") and updated.get("affect"):
        updated["inferred_affect"] = updated["affect"]
    updated["self_reported_mood"] = mood
    updated["self_reported_mood_source"] = "correction"
    updated["affect"] = CHECK_IN_MOOD_AFFECTS[mood].value
    strained = is_strained_check_in_mood(mood)
    if strained:
        updated["low_mood"] = True
        if updated.get("subject") in ("care_recipient", "both"):
            updated["caregiver_strain"] = True
    else:
        updated.pop("low_mood", None)
        updated.pop("caregiver_strain", None)
    return updated


def forgotten_metadata(metadata: dict) -> dict:
    """The reply's metadata with everything about the user's mood removed."""
    return {key: value for key, value in metadata.items() if key not in MOOD_KEYS}


async def _owned_reply(session: AsyncSession, user_id: str, message_id: str) -> Message:
    try:
        message_uuid = UUID(message_id)
    except ValueError:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    message = await session.scalar(
        select(Message)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(
            Message.id == message_uuid,
            Message.user_id == user_id,
            Message.role == "assistant",
            Conversation.privacy_mode == ConversationPrivacyMode.SAVED.value,
            Conversation.status != "deleted",
        )
    )
    if message is None or not _has_mood(message.message_metadata or {}):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return message


@router.get("/users/me/mood", response_model=MoodHistory)
async def mood_history(
    days: int = Query(30, ge=1, le=365),
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> MoodHistory:
    """Moods noted in the user's saved conversations, newest first."""
    since = datetime.now(UTC) - timedelta(days=days)
    async with session.begin():
        rows = (
            await session.execute(
                select(Message, Conversation.title)
                .join(Conversation, Conversation.id == Message.conversation_id)
                .where(
                    Message.user_id == user_id,
                    Message.created_at >= since,
                    Conversation.privacy_mode == ConversationPrivacyMode.SAVED.value,
                    Conversation.status != "deleted",
                    Message.role.in_(("user", "assistant")),
                )
                .order_by(Message.conversation_id, Message.created_at)
            )
        ).all()

    entries: list[MoodEntry] = []
    last_user_text: dict[str, str] = {}
    for message, title in rows:
        if message.role == "user":
            last_user_text[message.conversation_id] = message.content
            continue
        metadata = message.message_metadata or {}
        if metadata.get("greeting") or not _has_mood(metadata):
            continue
        chosen = metadata.get("self_reported_mood")
        # A guess on a turn only about the person they care for ("Mum keeps
        # asking to go home") is how that turn sounded, not the user's own
        # mood, so the page leaves it out, as the low-mood check does
        # (gmmar/caregiving.py). It still counts towards caregiver strain.
        if not chosen and metadata.get("subject") == "care_recipient":
            continue
        entries.append(
            MoodEntry(
                id=str(message.id),
                conversation_id=message.conversation_id,
                conversation_title=title,
                created_at=message.created_at if message.created_at.tzinfo else message.created_at.replace(tzinfo=UTC),
                chosen=chosen if chosen in CHECK_IN_MOOD_AFFECTS else None,
                chosen_source=metadata.get("self_reported_mood_source") if chosen else None,
                guessed=_guess(metadata),
                user_words=_excerpt(last_user_text.pop(message.conversation_id, None)),
            )
        )
    entries.sort(key=lambda entry: entry.created_at, reverse=True)
    return MoodHistory(entries=entries[:MAXIMUM_ENTRIES])


@router.patch("/users/me/mood/{message_id}", response_model=MoodEntry)
async def correct_mood(
    message_id: str,
    correction: MoodCorrection,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> MoodEntry:
    """The user says their mood that turn was something else."""
    async with session.begin():
        message = await _owned_reply(session, user_id, message_id)
        message.message_metadata = corrected_metadata(message.message_metadata or {}, correction.mood)
        title = await session.scalar(select(Conversation.title).where(Conversation.id == message.conversation_id))
        metadata = message.message_metadata
        created_at = message.created_at if message.created_at.tzinfo else message.created_at.replace(tzinfo=UTC)
    return MoodEntry(
        id=str(message.id),
        conversation_id=message.conversation_id,
        conversation_title=title,
        created_at=created_at,
        chosen=correction.mood,
        chosen_source="correction",
        guessed=_guess(metadata),
        user_words=None,
    )


@router.delete("/users/me/mood/{message_id}", status_code=204)
async def forget_mood(
    message_id: str,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    """Forget the mood noted on one turn (the conversation itself stays)."""
    async with session.begin():
        message = await _owned_reply(session, user_id, message_id)
        message.message_metadata = forgotten_metadata(message.message_metadata or {})
    return Response(status_code=204)
