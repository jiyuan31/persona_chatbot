"""How the user has felt lately, for a reply when they ask about it
("Have I been feeling better this week?").

Only what the user chose themselves: their Mood check-ins (one of six
feelings) and the mood buttons in chat. Never their check-in notes (the
note box says "only you can see it") and never the assistant's own guesses.
Only while Mood tracking is on, and never in a private session: the reply
is told why instead.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..conversation.privacy import ConversationPrivacyMode
from ..database.models import Conversation, Message, MoodCheckIn

DAYS = 14
MAXIMUM = 40

_ASKS = re.compile(
    r"\bhow\s+(?:have|has)\s+(?:i|my\s+mood)\s+(?:been|felt)\b"
    r"|\bhave\s+i\s+been\s+(?:feeling|doing|more|less|happier|sadder|better|worse|okay|ok|down|low|lonely|tired|worried)\b"
    r"|\b(?:am|was)\s+i\s+(?:feeling|doing)\s+(?:better|worse|any\s+better)\b"
    r"|\bhow\s+(?:was|did)\s+i\s+(?:feel|feeling|doing)\b"
    r"|\b(?:my|the)\s+mood\s+(?:lately|recently|this\s+week|last\s+week|this\s+month|been|changed|history)\b"
    r"|\bmy\s+(?:mood\s+)?check-?ins?\b"
    r"|\bhow\s+(?:is|was|has)\s+my\s+mood\b"
    r"|我(?:最近|这周|这几天)?(?:的)?心情(?:怎么样|如何|好吗)|我最近(?:感觉|过得)怎么样",
    re.IGNORECASE,
)

FEELING_WORDS = {
    "happy": "happy",
    "okay": "okay",
    "tired": "tired",
    "worried": "worried",
    "sad": "sad",
    "lonely": "lonely",
}
BUTTON_WORDS = {"okay": "doing okay", "tired": "tired", "struggling": "struggling"}


def asks_about_own_mood(message: str) -> bool:
    return bool(_ASKS.search(message))


def _when(moment: datetime, zone: ZoneInfo) -> str:
    local = (moment if moment.tzinfo else moment.replace(tzinfo=UTC)).astimezone(zone)
    return f"{local:%A}, {local:%B} {local.day}, {local.hour % 12 or 12}:{local:%M} {'am' if local.hour < 12 else 'pm'}"


_RULES = (
    "Answer kindly and plainly from these, in a sentence or two: what they "
    "chose most, and any change. Name days only if it helps. Never diagnose or "
    "call it depression or any condition, and do not read much into a few "
    "entries. If they have chosen sad, lonely, worried or struggling often, "
    "gently say that talking to someone they trust or their doctor can help. "
    "Their full history is on Your mood, under Check-in."
)


def mood_overview_note(
    check_ins: list[tuple[datetime, str]],
    chosen: list[tuple[datetime, str]],
    *,
    timezone: str,
) -> dict[str, str]:
    """Reference context. ``check_ins``: (when, feeling) from the Check-in
    page; ``chosen``: (when, mood) from the mood buttons in chat."""
    try:
        zone = ZoneInfo(timezone)
    except Exception:
        zone = ZoneInfo("UTC")
    entries = [(when, f"{FEELING_WORDS.get(feeling, feeling)} (Mood check-in)") for when, feeling in check_ins]
    entries += [(when, f"{BUTTON_WORDS.get(mood, mood)} (mood button in chat)") for when, mood in chosen]
    entries.sort(key=lambda entry: entry[0] if entry[0].tzinfo else entry[0].replace(tzinfo=UTC), reverse=True)
    if not entries:
        return {
            "type": "user_mood",
            "content": (
                f"The user asked about their own mood, but they have not chosen a "
                f"mood in the last {DAYS} days. Say so kindly, and that they can "
                "check in on the Check-in page whenever they like. Never guess how "
                "they have felt."
            ),
        }
    lines = [
        f"The user asked about their own mood. These are the moods they chose "
        f"themselves in the last {DAYS} days, newest first (their check-in notes "
        f"and your own guesses are not included). {_RULES}"
    ]
    lines += [f"- {_when(when, zone)}: {what}" for when, what in entries[:MAXIMUM]]
    return {"type": "user_mood", "content": "\n".join(lines)}


TRACKING_OFF_NOTE = {
    "type": "user_mood",
    "content": (
        "The user asked about their own mood, but Mood tracking is off, so you "
        "do not look at how they have felt. Say so kindly: they can see their "
        "check-ins on Your mood, under Check-in, and turn Mood tracking on there "
        "if they would like you to. Never guess how they have felt."
    ),
}
PRIVATE_NOTE = {
    "type": "user_mood",
    "content": (
        "This is a private session, so you cannot see how the user has felt. If "
        "they ask, say so kindly: they can see their check-ins on Your mood, "
        "under Check-in, or ask in a saved conversation."
    ),
}


async def chosen_moods(
    session: AsyncSession, *, user_id: str, now: datetime
) -> tuple[list[tuple[datetime, str]], list[tuple[datetime, str]]]:
    """The user's own choices from the last DAYS days: check-ins, and the
    mood buttons (or corrections on Your mood) in saved conversations."""
    since = now - timedelta(days=DAYS)
    check_ins = [
        (row.created_at, row.feeling)
        for row in await session.scalars(
            select(MoodCheckIn)
            .where(MoodCheckIn.user_id == user_id, MoodCheckIn.created_at >= since)
            .order_by(MoodCheckIn.created_at.desc())
            .limit(MAXIMUM)
        )
    ]
    rows = await session.scalars(
        select(Message)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(
            Message.user_id == user_id,
            Message.role == "assistant",
            Message.created_at >= since,
            Conversation.privacy_mode == ConversationPrivacyMode.SAVED.value,
            Conversation.status != "deleted",
        )
        .order_by(Message.created_at.desc())
    )
    chosen: list[tuple[datetime, str]] = []
    for message in rows:
        metadata: dict[str, Any] = message.message_metadata or {}
        mood = metadata.get("self_reported_mood")
        if isinstance(mood, str):
            chosen.append((message.created_at, mood))
        if len(chosen) >= MAXIMUM:
            break
    return check_ins, chosen
