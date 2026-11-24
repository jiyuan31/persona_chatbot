"""Reminders asked for in chat: detection, checking the proposal, and the
note that tells the reply what happened.

A reminder from chat is only ever a proposal. It is stored in the reply's
metadata ("reminder_proposal") and shown as a card; nothing is saved until
the user presses "Set reminder" on it (POST /users/me/reminders with the
reply's id).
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


def awaiting_reminder_time(stored_history: list[dict[str, Any]]) -> bool:
    """The last reply asked what time a reminder should be (outcome
    "missing_time"), so this message may be the answer: "2:30" got "I have
    successfully set your reminder" with no card, because it does not say
    "remind me"."""
    for turn in reversed(stored_history):
        if turn.get("role") == "assistant":
            return (turn.get("metadata") or {}).get("reminder_outcome") == "missing_time"
    return False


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


def missing_time(
    extraction: ReminderExtraction,
    *,
    user_message: str,
    timezone: str,
    now: datetime,
) -> dict[str, str] | None:
    """What a request that only lacks a time is about, so the reply can ask
    for just the time: "Set me a reminder about a meeting on November 20th"
    got "would you like to provide those details here?". None when more
    than the time is unclear (what it is for, or a date in the past)."""
    title = " ".join(extraction.title.split())
    if not title or _invents_numbers(title, user_message):
        return None
    if extraction.time_of_day is not None:
        try:
            parse_time_of_day(extraction.time_of_day)
            return None  # a time was read, so something else was unclear
        except ValueError:
            pass
    when = ""
    if extraction.start_date:
        try:
            start = date.fromisoformat(extraction.start_date)
        except ValueError:
            return None
        if start < local_date(now, timezone):
            return None
        when = f"{DAY_NAMES[start.weekday()]} {start.day} {start.strftime('%B')}"
    return {"title": title, "when": when}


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
# Without it, the reply said "I am unable to set reminders... add this to
# your device's calendar" even when told why this one could not be set.
_THIS_APP_SETS_REMINDERS = (
    "This app does set reminders (here in chat, or on its Reminders page): "
    "never say you cannot set reminders, and never suggest a phone "
    "calendar or another app instead. "
)

REMINDER_NOTES = {
    "proposed": (
        _THIS_APP_SETS_REMINDERS
        + "The user asked for a reminder. A card under your reply asks them to "
        "confirm it: {title!r}, {schedule}. It is NOT set until they press "
        "\"Set reminder\" on the card, so never say it is set or saved; say "
        "briefly that they can set it with the card below, or change it "
        "there with \"Edit\". " + _NO_ADVICE
    ),
    "unclear": (
        _THIS_APP_SETS_REMINDERS
        + "The user asked for a reminder, but it was not clear what or when, so "
        "no reminder was offered. Ask briefly what they would like to be "
        "reminded of and at what time, or mention they can add one on the "
        "Reminders page. Never say a reminder is set. " + _NO_ADVICE
    ),
    "missing_time": (
        _THIS_APP_SETS_REMINDERS
        + "The user asked for a reminder about {title!r}{when_text}, but gave "
        "no time of day, so no reminder was offered yet. Ask only what time "
        "they would like it, naming what it is for{when_ask} so they can "
        "correct it if that is wrong, e.g. \"What time is your meeting on "
        "Friday 20 November?\". Ask nothing else about it. Never say a "
        "reminder is set. " + _NO_ADVICE
    ),
    "not_set": (
        _THIS_APP_SETS_REMINDERS
        + "Your last reply asked what time a reminder should be, and this "
        "message did not give one, so no reminder was set. Never say a "
        "reminder is set. Do not ask for the time again; if it fits, mention "
        "once that they can tell you the time or add it on the Reminders page. "
        + _NO_ADVICE
    ),
    "unavailable": (
        _THIS_APP_SETS_REMINDERS
        + "The user asked for a reminder, but it could not be prepared just "
        "now. Nothing was set: say so, and that they can try again or add it "
        "on the Reminders page. " + _NO_ADVICE
    ),
    "private": (
        _THIS_APP_SETS_REMINDERS
        + "The user asked for a reminder. Reminders cannot be set from a "
        "private session, so nothing was set. Say so kindly, and that they "
        "can add it on the Reminders page or ask in a saved conversation."
    ),
}


def reminder_note(outcome: str, proposal: dict[str, Any] | None = None) -> dict[str, str]:
    """``proposal`` is the card for "proposed", or what the request is about
    ({"title", "when"}) for "missing_time"."""
    content = REMINDER_NOTES[outcome]
    if outcome == "missing_time" and proposal is not None:
        when = proposal.get("when", "")
        content = content.format(
            title=proposal["title"],
            when_text=f" on {when}" if when else "",
            when_ask=" and the day" if when else "",
        )
    elif proposal is not None:
        content = content.format(title=proposal["title"], schedule=describe_schedule(proposal))
    return {"type": "reminder_request", "content": content}
