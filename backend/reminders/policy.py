"""Reminders asked for in chat: detection, checking the proposal, and the
note that tells the reply what happened.

A reminder from chat is only ever a proposal. It is stored in the reply's
metadata ("reminder_proposal") and shown as a card; nothing is saved until
the user presses Confirm (POST /users/me/reminders with the reply's id).
"""

import re
from datetime import date, datetime
from typing import Any

from .models import CHECK_IN_TITLE, ReminderExtraction
from .schedule import local_date, local_midnight, next_occurrence, parse_time_of_day

# "Remind me to take my pills at 8", "Can you set a reminder for Friday",
# "提醒我明天看医生". Not "That reminds me of my mother", "You remind me of
# her", or "Don't remind me".
_REMINDER_REQUEST = re.compile(
    r"\bremind\s+(?:me|us)\b(?!\s+of\b)"
    r"|\b(?:set|add|create|make|put\s+in|schedule)\s+(?:up\s+)?(?:me\s+)?"
    r"(?:a|an|another)\s+(?:daily\s+|weekly\s+)?reminders?\b"
    r"|提醒我|设(?:置)?(?:一个|个)?提醒",
    re.IGNORECASE,
)
_NO_REMINDER = re.compile(
    r"\b(?:don't|do not|never|stop|no need to)\s+(?:\w+\s+)?remind",
    re.IGNORECASE,
)
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")

DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def asks_for_reminder(message: str) -> bool:
    return bool(_REMINDER_REQUEST.search(message)) and not _NO_REMINDER.search(message)


def _invents_numbers(title: str, user_message: str) -> bool:
    """A number in the title the user never wrote ("Take 2 tablets"):
    a reminder restates the user's own words and never adds a dose."""
    said = set(_NUMBER.findall(user_message))
    return any(number not in said for number in _NUMBER.findall(title))


def proposal_from_extraction(
    extraction: ReminderExtraction,
    *,
    user_message: str,
    timezone: str,
    now: datetime,
) -> dict[str, Any] | None:
    """The reminder to offer, or None when the request is unclear (no time,
    a weekly reminder without days, a date in the past, an invented number)."""
    title = " ".join(extraction.title.split())
    if not extraction.found or not title or extraction.time_of_day is None:
        return None
    try:
        parse_time_of_day(extraction.time_of_day)
    except ValueError:
        return None
    if _invents_numbers(title, user_message):
        return None
    days = sorted({day for day in extraction.days_of_week if 0 <= day <= 6})
    repeat = extraction.repeat
    if extraction.kind == "check_in":
        # The check-in is the one daily check-in, as on the Reminders page.
        title, repeat, days = CHECK_IN_TITLE, "daily", []
    if repeat == "weekly" and not days:
        return None
    today = local_date(now, timezone)
    start = today
    if extraction.start_date:
        try:
            start = date.fromisoformat(extraction.start_date)
        except ValueError:
            return None
        if start < today:
            return None
    proposal = {
        "state": "pending",
        "kind": extraction.kind,
        "title": title,
        "repeat": repeat,
        "days_of_week": days if repeat == "weekly" else [],
        "time_of_day": extraction.time_of_day,
        "start_date": start.isoformat(),
        "timezone": timezone,
    }
    first = next_occurrence(
        repeat=proposal["repeat"],
        days_of_week=proposal["days_of_week"],
        time_of_day=proposal["time_of_day"],
        starts_at=local_midnight(start, timezone),
        timezone=timezone,
        after=now,
    )
    if first is None:
        return None
    return proposal


def describe_schedule(proposal: dict[str, Any]) -> str:
    """"every day at 08:00", "on Mondays and Thursdays at 14:30", "on 2026-11-05 at 09:00"."""
    at = f"at {proposal['time_of_day']}"
    if proposal["repeat"] == "daily":
        return f"every day {at}"
    if proposal["repeat"] == "weekly":
        names = [f"{DAY_NAMES[day]}s" for day in proposal["days_of_week"]]
        joined = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
        return f"on {joined} {at}"
    return f"on {proposal['start_date']} {at}"


_NO_ADVICE = (
    "Never give advice about doses, timing changes or missed medicine; a "
    "reminder only repeats the user's own schedule."
)

REMINDER_NOTES = {
    "proposed": (
        "The user asked for a reminder. A card under your reply asks them to "
        "confirm it: {title!r}, {schedule}. It is NOT set until they press "
        "Confirm, so never say it is set or saved; say briefly that they can "
        "confirm it below. " + _NO_ADVICE
    ),
    "unclear": (
        "The user asked for a reminder, but it was not clear what or when, so "
        "no reminder was offered. Ask briefly what they would like to be "
        "reminded of and at what time, or mention they can add one on the "
        "Reminders page. Never say a reminder is set. " + _NO_ADVICE
    ),
    "unavailable": (
        "The user asked for a reminder, but it could not be prepared just "
        "now. Nothing was set: say so, and that they can try again or add it "
        "on the Reminders page. " + _NO_ADVICE
    ),
    "private": (
        "The user asked for a reminder. Reminders cannot be set from a "
        "private session, so nothing was set. Say so kindly, and that they "
        "can add it on the Reminders page or ask in a saved conversation."
    ),
}


def reminder_note(outcome: str, proposal: dict[str, Any] | None = None) -> dict[str, str]:
    content = REMINDER_NOTES[outcome]
    if proposal is not None:
        content = content.format(title=proposal["title"], schedule=describe_schedule(proposal))
    return {"type": "reminder_request", "content": content}
