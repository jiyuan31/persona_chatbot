"""The user's own reminders, for a reply that is asked about them.

"What do I have today?", "When is my doctor's appointment?" and "Did I set a
reminder for my pills?" are common questions, and the reply only ever saw a
reminder while one was being set up, so it could only dodge them. The
reminders are the user's own, in this app, so nothing leaves it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from .policy import DAY_NAMES
from .schedule import as_utc, parse_time_of_day, zone

_ASKS = re.compile(
    r"\b(?:my|any|the|all)\s+reminders?\b"
    r"|\breminders?\s+(?:for|today|tomorrow|set)\b"
    r"|\bwhat\s+(?:do|have)\s+i\s+(?:got|have|planned)\b"
    r"|\bwhat(?:'s|’s|\s+is)\s+(?:on|planned|happening)\b"
    r"|\bmy\s+(?:schedule|calendar|plans?|appointments?)\b"
    r"|\b(?:appointment|doctor'?s|dentist|check-?up)\b[^.!]*\?"
    r"|\bwhen\s+(?:is|are)\s+my\b"
    r"|\bdid\s+i\s+(?:take|set|do|miss)\b"
    r"|\bhave\s+i\s+(?:taken|done|missed|set)\b"
    r"|\bwhat\s+time\s+(?:is|are|do\s+i)\b[^.!]*\b(?:my|pills?|medicine|medication|appointment)\b"
    r"|\bam\s+i\s+(?:busy|free)\b"
    r"|我的提醒|有什么提醒|有什么安排|今天.*安排|明天.*安排",
    re.IGNORECASE,
)

KIND_WORDS = {
    "medication": "medicine",
    "appointment": "appointment",
    "activity": "activity",
    "custom": "reminder",
}
_RESPONSE_WORDS = {
    "done": "marked Done",
    "skipped": "skipped",
    "missed": "not answered (missed)",
    "snoozed": "snoozed",
    "none": "showing now, not answered yet",
}


def asks_about_reminders(message: str) -> bool:
    return bool(_ASKS.search(message))


# Deciding what to do about a dose, not asking when it is: "Should I take
# another one?", "Can I skip it?", "I took it twice".
_DOSE_DECISION = re.compile(
    r"\b(?:should|shall|can|could|may)\s+i\b|\bis\s+it\s+(?:ok|okay|safe|alright)\b"
    r"|\b(?:another|again|extra|double|doubl\w+|twice|skip\w*|too\s+(?:many|much))\b"
    r"|要不要|可以吃|再吃|多吃",
    re.IGNORECASE,
)


def is_schedule_question(message: str) -> bool:
    """A question about the user's own schedule or reminders ("Did I take my
    pill today?", "When is my dentist?"), answered from their reminders: no
    health sources, and no "not medical advice" note under it. A question
    about what to do with a dose is not one."""
    return asks_about_reminders(message) and not _DOSE_DECISION.search(message)


@dataclass(frozen=True)
class Shown:
    """One time a reminder was shown, and what the user did."""

    reminder_id: Any
    due_at: datetime
    response: str
    sent: bool


def clock(time_of_day: str) -> str:
    """"08:00" -> "8:00 am"."""
    at = parse_time_of_day(time_of_day)
    return f"{at.hour % 12 or 12}:{at.minute:02d} {'am' if at.hour < 12 else 'pm'}"


def _due_on(reminder: dict[str, Any], day: date) -> bool:
    if reminder["start_date"] > day:
        return False
    if reminder["repeat"] == "daily":
        return True
    if reminder["repeat"] == "weekly":
        return day.weekday() in (reminder["days_of_week"] or [])
    return reminder["start_date"] == day


def _schedule(reminder: dict[str, Any]) -> str:
    at = clock(reminder["time_of_day"])
    if reminder["repeat"] == "daily":
        return f"every day at {at}"
    if reminder["repeat"] == "weekly":
        names = [f"{DAY_NAMES[day]}s" for day in reminder["days_of_week"] or []]
        joined = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
        return f"on {joined} at {at}" if names else f"weekly at {at}"
    day = reminder["start_date"]
    return f"once, on {day:%A}, {day:%B} {day.day}, {day.year}, at {at}"


def _what_happened(reminder: dict[str, Any], day: date, shown: list[Shown], now_local: datetime) -> str:
    zone_name = reminder["timezone"]
    times = [s for s in shown if s.reminder_id == reminder["id"] and as_utc(s.due_at).astimezone(zone(zone_name)).date() == day]
    if times:
        last = max(times, key=lambda s: as_utc(s.due_at))
        if last.response == "none" and not last.sent:
            return "snoozed, showing again soon"
        return _RESPONSE_WORDS.get(last.response, last.response)
    at = parse_time_of_day(reminder["time_of_day"])
    if day > now_local.date() or (day == now_local.date() and (at.hour, at.minute) > (now_local.hour, now_local.minute)):
        return "still to come"
    return "time has passed"


def _day_lines(label: str, day: date, reminders: list[dict[str, Any]], shown: list[Shown], now_local: datetime) -> list[str]:
    due = sorted(
        (r for r in reminders if r["status"] in ("active", "done") and _due_on(r, day)),
        key=lambda r: r["time_of_day"],
    )
    heading = f"{label} ({day:%A}, {day:%B} {day.day}):"
    if not due:
        return [f"{heading} nothing."]
    lines = [heading]
    for r in due:
        line = f"- {clock(r['time_of_day'])}: {r['title']} ({KIND_WORDS.get(r['kind'], 'reminder')})"
        line += f", {_what_happened(r, day, shown, now_local)}"
        if r.get("notes"):
            line += f". Their note: {r['notes']}"
        lines.append(line + ".")
    return lines


_RULES = (
    "Use them to answer questions about the user's plans, appointments or "
    "reminders, naming the time. Start with the answer itself (“Your "
    "blood pressure pill is at 8:00 am, so it is still to come.”): a plain "
    "question about their schedule needs no opening about how they feel or how "
    "confusing it can be. Never invent a reminder that is not listed: if "
    "none matches, say you don't see one, and that they can ask you to set it or "
    "add it on the Reminders page. “Marked Done” only means they pressed "
    "Done on the reminder; it is not proof a medicine was taken. If they are "
    "unsure whether they took a medicine, never tell them to take it again or to "
    "skip it: suggest checking their pill organiser or asking their pharmacist. "
    "Never give advice about doses."
)


def reminders_overview_note(
    reminders: list[dict[str, Any]],
    shown: list[Shown],
    *,
    now: datetime,
    timezone: str,
) -> dict[str, str]:
    """Reference context: today's and tomorrow's reminders, what happened to
    each so far today, and every reminder's schedule. The Mood check-in
    reminder is left out: it is not a plan."""
    mine = [r for r in reminders if r["kind"] != "check_in" and r["status"] in ("active", "paused", "done")]
    if not mine:
        return {
            "type": "user_reminders",
            "content": (
                "The user has no reminders in this app. If they ask about their "
                "plans or reminders, say you don't see any, and that they can ask "
                "you to set one or add it on the Reminders page. Never invent one."
            ),
        }
    now_local = as_utc(now).astimezone(zone(timezone))
    today = now_local.date()
    lines = [f"The user's reminders in this app, as of {clock(f'{now_local:%H:%M}')} today. {_RULES}"]
    lines += _day_lines("Today", today, mine, shown, now_local)
    lines += _day_lines("Tomorrow", today + timedelta(days=1), mine, shown, now_local)
    lines.append("All their reminders:")
    for r in mine:
        if r["status"] == "done":
            continue  # a one-off that has happened: listed above if it was today
        state = " (paused: it will not be shown until they resume it)" if r["status"] == "paused" else ""
        lines.append(f"- {r['title']} ({KIND_WORDS.get(r['kind'], 'reminder')}), {_schedule(r)}{state}.")
    return {"type": "user_reminders", "content": "\n".join(lines)}


PRIVATE_NOTE = {
    "type": "user_reminders",
    "content": (
        "This is a private session, so you cannot see the user's reminders here. "
        "If they ask about their plans or reminders, say so kindly: they can see "
        "them on the Reminders page, or ask in a saved conversation."
    ),
}
