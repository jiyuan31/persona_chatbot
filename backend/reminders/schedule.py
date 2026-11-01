"""When a reminder is next due.

Reminders keep wall-clock time in the user's own time zone ("8:00 every
morning"), so each occurrence is built in local time with ``zoneinfo`` and
only then converted to UTC: across a daylight-saving change the reminder
stays at 8:00 local and its UTC time moves by an hour.
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

REPEATS = ("none", "daily", "weekly")


def zone(name: str) -> ZoneInfo:
    """The IANA time zone ``name``; ValueError if it is not one."""
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"Unknown time zone: {name!r}") from exc


def parse_time_of_day(value: str) -> time:
    """"HH:MM" (24-hour); ValueError otherwise."""
    hours, separator, minutes = value.partition(":")
    if not separator or len(hours) != 2 or len(minutes) != 2:
        raise ValueError("Use HH:MM for the time.")
    return time(int(hours), int(minutes))


def as_utc(value: datetime) -> datetime:
    # SQLite returns naive datetimes; everything stored here is UTC.
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def local_midnight(day: date, timezone: str) -> datetime:
    """Start of ``day`` in ``timezone``, in UTC (``starts_at``)."""
    return datetime.combine(day, time(0, 0), tzinfo=zone(timezone)).astimezone(UTC)


def local_date(moment: datetime, timezone: str) -> date:
    return as_utc(moment).astimezone(zone(timezone)).date()


def next_occurrence(
    *,
    repeat: str,
    days_of_week: list[int],
    time_of_day: str,
    starts_at: datetime,
    timezone: str,
    after: datetime,
) -> datetime | None:
    """First occurrence strictly after ``after`` and not before ``starts_at``.

    A one-off ("none") reminder is due at the first ``time_of_day`` on or
    after its start day; it is the dispatcher, not this function, that stops
    it after it fires. Weekly reminders fire on ``days_of_week`` (0 = Monday).
    Returns None only for a weekly reminder with no days.
    """
    if repeat not in REPEATS:
        raise ValueError(f"Unknown repeat: {repeat!r}")
    if repeat == "weekly" and not days_of_week:
        return None
    tz = zone(timezone)
    at = parse_time_of_day(time_of_day)
    starts_at = as_utc(starts_at)
    after = as_utc(after)
    day = max(starts_at.astimezone(tz).date(), after.astimezone(tz).date())
    # Eight days covers every weekly pattern, plus a time already past today.
    for offset in range(9):
        candidate_day = day + timedelta(days=offset)
        if repeat == "weekly" and candidate_day.weekday() not in days_of_week:
            continue
        # A time skipped by "spring forward" (02:30) resolves to the same
        # instant one hour later in local time (03:30); a repeated "fall
        # back" time uses its first occurrence. Both are what a clock does.
        candidate = datetime.combine(candidate_day, at, tzinfo=tz).astimezone(UTC)
        if candidate > after and candidate >= starts_at:
            return candidate
    return None  # pragma: no cover - unreachable for valid input
