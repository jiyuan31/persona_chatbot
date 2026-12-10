"""Today's date and time for the reply, in the user's own time zone.

Without it the model had no date at all, and "Which date today?" got "I am
unable to check live calendar dates" with a line of filler, which is unkind
to someone who asks because they have lost track of the day. The browser
sends its time zone with each message (frontend-next/lib/api.ts).
"""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def _clock(moment: datetime) -> str:
    return f"{moment.hour % 12 or 12}:{moment:%M} {'am' if moment.hour < 12 else 'pm'}"


def current_date_note(now: datetime, timezone: str | None) -> dict[str, str]:
    """Reference context for every reply (approved_context)."""
    zone = None
    if timezone:
        try:
            zone = ZoneInfo(timezone)
        except (ZoneInfoNotFoundError, ValueError):
            zone = None
    moment = now.astimezone(zone or UTC)
    day = f"{moment:%A}, {moment:%B} {moment.day}, {moment.year}"
    use = (
        "Say it plainly when the user asks the date, the day or the time, and "
        "use it for anything that depends on it (“Is it the weekend?”, "
        "“How long until Christmas?”, whether it is morning or evening). "
        "Do not mention it otherwise."
    )
    if zone is None:
        return {
            "type": "current_date",
            "content": (
                f"Today is {day} (UTC; the user's time zone is unknown, so near "
                "midnight it may be a day off, and you do not know their local "
                f"time: if they ask the time, say you can't tell). {use}"
            ),
        }
    return {
        "type": "current_date",
        "content": f"For the user it is now {day}, {_clock(moment)} ({timezone}). {use}",
    }
